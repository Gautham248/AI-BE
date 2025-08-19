import asyncio
import json
import logging
import os
from typing import List, Optional
from langchain.output_parsers import PydanticOutputParser
from langchain.prompts import PromptTemplate
from langchain_aws import ChatBedrock
# MEMORY OPTIMIZATION: Import LLM manager for singleton pattern
from util.llm_manager import llm_manager
from langchain.schema import HumanMessage
from langchain.chains.llm import LLMChain
from neo4j import AsyncGraphDatabase

from pydantic import BaseModel, Field
from client.data_source.mongodb import add_modifications_markdown_to_notebook_collection
from service.fuzzy_hash_diff_service import generate_diff_using_fuzzy_hash
from service.graph.construct_graph import create_graph
from service.modifications_model import ModificationsModel
from util.loaders import get_document_chunks
from util.s3_client import get_object_from_aws_url
from client.graph.neo4j.cypher.aggregated_modifications_query import (
    modifications_query,
)


logging.basicConfig(level=logging.INFO)

NEO4J_URL = os.getenv("NEO4J_URL", "bolt://localhost:7687")

async_driver = AsyncGraphDatabase.driver(NEO4J_URL, auth=("neo4j", "compare123"))

# MEMORY OPTIMIZATION: Use LLM manager singleton instead of creating new instance
modifications_generation_llm = llm_manager.get_sonnet_model(temperature=0, max_tokens=10000)


# class ChangesByPriority(BaseModel):
#     critical: Optional[List[str]] = Field(
#         [],
#         description="Additions or Removals which are critical. It should be in *rich markdown* format.",
#     )
#     high_priority: Optional[List[str]] = Field(
#         [],
#         description="Additions or Removals which are of high priority. It should be in *rich markdown* format.",
#     )
#     medium_priority: Optional[List[str]] = Field(
#         [],
#         description="Additions or Removals which are of medium priority. It should be in *rich markdown* format.",
#     )
#     low_priority: Optional[List[str]] = Field(
#         [],
#         description="Additions or Removals which are of low priority. It should be in *rich markdown* format.",
#     )


# class ModificationsModel(BaseModel):
#     """
#     Ignore simple letter additions and removals and case changes.
#     Ignore table additions and removals and figure additions and removals.
#     Ignore unimportant additions and removals.
#     """

#     deadlines: Optional[List[str]] = Field(
#         [],
#         description="Additions in human-readable *rich markdown* sentences which corresponds to deadlines or anything that needs to tbe done within a timeframe.",
#     )
#     changes_by_priority: Optional[ChangesByPriority] = Field(
#         ChangesByPriority(),
#         description="List the Additions and Removals according to different priorities in human-readable *rich markdown* sentences.",
#     )
#     retroactive: Optional[List[str]] = Field(
#         [],
#         description="Additions which have any retroactive elements in it. It should sound professional and should be in *rich markdown* format.",
#     )
#     actions: Optional[List[str]] = Field(
#         [],
#         description="Additions which include any actions to be performed. It should sound professional and should be in *rich markdown* format.",
#     )


modifications_model_parser = PydanticOutputParser(pydantic_object=ModificationsModel)


modifications_summary_prompt = PromptTemplate(
    template="""
    You are a helpful assistant that summarizes graph relationship changes.

Below is a chunk of changes (in JSON format), showing additions and removals of relationships between entities.
You *should not hallucinate*.

Chunk: \n{chunk}\n

Please analyze and return response according to the following **structured format**.

{format_instructions}
    """,
    input_variables=["chunk", "format_instructions"],
)

summary_prompt = PromptTemplate.from_template(
    "Summarize the following content:\n\n{input_text}"
)
summary_chain = LLMChain(
    llm=modifications_generation_llm, prompt=summary_prompt, verbose=False
)
table_prompt = PromptTemplate.from_template(
    """
Convert the following summary into a markdown table with columns: Topic, Key Points, and Notes.
If there is no summary, don't return anything and don't explain. Just return an empty string.

Summary:
{summary}
"""
)
table_chain = LLMChain(
    llm=modifications_generation_llm, prompt=table_prompt, verbose=False
)

# MEMORY OPTIMIZATION: Reduced semaphore from 10 to 3 to limit concurrent processing
markdown_table_semaphore = asyncio.Semaphore(3)


def yield_chunks(results, chunk_size=50):
    chunk = []
    for record in results:
        chunk.append({"source": record["source"], "changes": record["changes"]})
        if len(chunk) >= chunk_size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


# MEMORY OPTIMIZATION: Reduced semaphore from 10 to 3 to limit concurrent processing
modifications_semaphore = asyncio.Semaphore(3)


async def process_modification_chunk(chunk, i, final_modifications_list_inside):
    async with modifications_semaphore:
        print("\n\n$$$$$$$$$$$$$$$$$$ CALLED ", i)
        input_json = json.dumps(chunk, indent=2)
        _prompt = modifications_summary_prompt.format(
            chunk=input_json,
            format_instructions=modifications_model_parser.get_format_instructions(),
        )

        try:
            response = await modifications_generation_llm.ainvoke(
                [HumanMessage(content=_prompt)]
            )
            # print("Response GOT: ", response)

            modifications_parsed = modifications_model_parser.parse(response.content)
            # print("Parsed Response: ", modifications_parsed)

            # Correctly extend lists instead of using * with append
            final_modifications_list_inside.deadlines.extend(
                modifications_parsed.deadlines or []
            )
            final_modifications_list_inside.changes_by_priority.critical.extend(
                modifications_parsed.changes_by_priority.critical or []
            )
            final_modifications_list_inside.changes_by_priority.high_priority.extend(
                modifications_parsed.changes_by_priority.high_priority or []
            )
            final_modifications_list_inside.changes_by_priority.medium_priority.extend(
                modifications_parsed.changes_by_priority.medium_priority or []
            )
            final_modifications_list_inside.changes_by_priority.low_priority.extend(
                modifications_parsed.changes_by_priority.low_priority or []
            )
            final_modifications_list_inside.retroactive.extend(
                modifications_parsed.retroactive or []
            )
            final_modifications_list_inside.actions.extend(
                modifications_parsed.actions or []
            )

        except Exception as e:
            print(f"Error processing chunk {i}: {e}")
            # Optionally, log the error or handle it as needed


async def process_and_save_chunk(notebook_id):
    final_modifications_list_inside = ModificationsModel()
    async with async_driver.session() as session:
        result = await session.run(modifications_query, graph_id=notebook_id)
        records = await result.data()

        tasks = []
        for i, chunk in enumerate(yield_chunks(records, chunk_size=20)):
            tasks.append(
                process_modification_chunk(chunk, i, final_modifications_list_inside)
            )

    await asyncio.gather(*tasks, return_exceptions=True)
    return final_modifications_list_inside


def chunk_list(sentences, chunk_size=100):
    for i in range(0, len(sentences), chunk_size):
        yield sentences[i : i + chunk_size]


async def make_table(sentences: List[str], chunk_size: int = 50) -> str:
    partial_summaries = []
    markdown_table = ""

    for chunk in chunk_list(sentences, chunk_size):
        input_text = "\n".join(chunk)
        async with markdown_table_semaphore:
            summary = await summary_chain.arun({"input_text": input_text})
        partial_summaries.append(summary)

    combined = "\n".join(partial_summaries)
    async with markdown_table_semaphore:
        final_summary = await summary_chain.arun({"input_text": combined})
        markdown_table = await table_chain.arun({"summary": final_summary})
        # TODO arun() is deprecated, use ainvoke()

    # return final_summary
    return markdown_table


async def make_table_from_lists_of_sentences(
    lists_of_sentences: List[List[str]],
) -> List[str]:
    tables = await asyncio.gather(
        *[make_table(sentences) for sentences in lists_of_sentences]
    )

    return tables


def modifications_to_markdown(
    modifications: ModificationsModel, generated_tables
) -> str:
    markdown_content = []

    # Deadlines
    if modifications.deadlines and any(modifications.deadlines):
        markdown_content.append("## Deadlines")
        markdown_content.append("")
        markdown_content.append(generated_tables[0])
        markdown_content.append("")
        # for deadline in modifications.deadlines:
        #     # for deadline in deadline_list:
        #     markdown_content.append(f"- {deadline}")
        markdown_content.append("")

    # Changes by Priority
    priority_sections = [
        ("Critical Changes", modifications.changes_by_priority.critical),
        ("High Priority Changes", modifications.changes_by_priority.high_priority),
        ("Medium Priority Changes", modifications.changes_by_priority.medium_priority),
        ("Low Priority Changes", modifications.changes_by_priority.low_priority),
    ]

    markdown_content.append("## Changes")
    for idx, (section_name, priority_list) in enumerate(priority_sections, 1):
        if priority_list and any(priority_list):
            markdown_content.append(f"### {section_name}")
            markdown_content.append("")
            markdown_content.append(generated_tables[idx])
            markdown_content.append("")
            # for sublist in priority_list:
            # for item in priority_list:
            #     markdown_content.append(f"- {item}")
            markdown_content.append("")

    # Retroactive Changes
    if modifications.retroactive and any(modifications.retroactive):
        markdown_content.append("## Retroactive Changes")
        markdown_content.append("")
        markdown_content.append(generated_tables[5])
        markdown_content.append("")
        # for item in modifications.retroactive:
        #     # for item in retroactive_list:
        #     markdown_content.append(f"- {item}")
        markdown_content.append("")

    # Actions
    if modifications.actions and any(modifications.actions):
        markdown_content.append("## Actions")
        markdown_content.append("")
        markdown_content.append(generated_tables[6])
        markdown_content.append("")
        # for action in modifications.actions:
        #     # for action in action_list:
        #     markdown_content.append(f"- {action}")
        markdown_content.append("")

    return "\n".join(markdown_content)


def save_modifications(
    modifications: ModificationsModel,
    generated_tables,
    filename: Optional[str] = "modifications-orig.md",
    notebook_id: Optional[str] = None,
):
    markdown_content = modifications_to_markdown(modifications, generated_tables)

    # with open(filename, "w", encoding="utf-8") as f:
    #     f.write(markdown_content)

    print("Markdown Content: ", markdown_content)

    add_modifications_markdown_to_notebook_collection(
        notebook_id=notebook_id, key="difference", value=markdown_content
    )


async def generate_difference(
    notebook_id: str,
    s3_urls: List[str] = [
        "https://regtech-notebooks.s3.us-east-2.amazonaws.com/Audit-v1.md",
        "https://regtech-notebooks.s3.us-east-2.amazonaws.com/Audit-v2.md",
    ],
):
    # TODO Make the lock false if any exception occurs
    # for idx, s3_url in enumerate(s3_urls, 1):
    #     local_document_path = get_object_from_aws_url(s3_url)
    #     chunks = get_document_chunks(document_path=local_document_path)

    #     # TODO Construct the graph for both documents

    #     await create_graph(chunks, f"v{idx}", notebook_id)

    # _final_modifications_list = await process_and_save_chunk(notebook_id)
    _final_modifications_list = await generate_diff_using_fuzzy_hash(s3_urls=s3_urls)
    generated_tables = await make_table_from_lists_of_sentences(
        [
            _final_modifications_list.deadlines,
            _final_modifications_list.changes_by_priority.critical,
            _final_modifications_list.changes_by_priority.high_priority,
            _final_modifications_list.changes_by_priority.medium_priority,
            _final_modifications_list.changes_by_priority.low_priority,
            _final_modifications_list.retroactive,
            _final_modifications_list.actions,
        ]
    )

    save_modifications(
        _final_modifications_list, generated_tables, notebook_id=notebook_id
    )

    add_modifications_markdown_to_notebook_collection(
        notebook_id=notebook_id, key="difference_locked", value=False
    )
