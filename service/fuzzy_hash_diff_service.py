import asyncio
import ssdeep
from typing import Dict, List, Optional
from langchain_aws import ChatBedrock
# MEMORY OPTIMIZATION: Import LLM manager for singleton pattern
from util.llm_manager import llm_manager
from langchain_text_splitters import MarkdownHeaderTextSplitter
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_community.document_loaders import TextLoader
from service.modifications_model import ChangesByPriority, ModificationsModel

from util.s3_client import get_object_from_aws_url


# TODO You need to install sudo apt install -y libfuzzy-dev in the system


def document_loader(s3_url):
    file_path = get_object_from_aws_url(s3_url=s3_url)
    loader = TextLoader(file_path)

    documents = loader.load()

    splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[
            ("#", "Header 1"),
            ("##", "Header 2"),
            ("###", "Header 3"),
        ]
    )
    chunks = splitter.split_text(documents[0].page_content)

    for chunk in chunks:
        fuzzy_hash = ssdeep.hash(chunk.page_content)
        print("\n\nChunks: ", chunk)
        print("Fuzzy Hash: ", fuzzy_hash)

    return [
        (chunk.metadata, chunk.page_content, ssdeep.hash(chunk.page_content))
        for chunk in chunks
    ]


async def compare_documents(s3_url_1, s3_url_2):
    chunks1 = document_loader(s3_url_1)
    chunks2 = document_loader(s3_url_2)

    similar_chunk_pairs = []

    print(f"Comparing {s3_url_1} and {s3_url_2}:")

    # Gets all the pairs with similarity greater than 40
    # for metadata1, content1, hash1 in chunks1:
    #     for metadata2, content2, hash2 in chunks2:
    #         # Compare fuzzy hashes with a similarity threshold
    #         similarity = ssdeep.compare(hash1, hash2)
    #         if 40 < similarity < 100:  # Similar but not identical
    #             similar_chunk_pairs.append(
    #                 {
    #                     "metadata1": metadata1,
    #                     "content1": content1,
    #                     "metadata2": metadata2,
    #                     "content2": content2,
    #                     "similarity": similarity,
    #                 }
    #             )

    # Gets the pair with the highest similarity less than 100
    for metadata1, content1, hash1 in chunks1:
        best_match = {"similarity": 0, "metadata2": None, "content2": None}

        for metadata2, content2, hash2 in chunks2:
            similarity = ssdeep.compare(hash1, hash2)

            if 40 < similarity < 100 and similarity > best_match["similarity"]:
                best_match = {
                    "similarity": similarity,
                    "metadata2": metadata2,
                    "content2": content2,
                }

        if best_match["metadata2"] is not None:
            similar_chunk_pairs.append(
                {
                    "metadata1": metadata1,
                    "content1": content1,
                    "metadata2": best_match["metadata2"],
                    "content2": best_match["content2"],
                    "similarity": best_match["similarity"],
                }
            )

    print("Similar Chunks: ", similar_chunk_pairs)

    return similar_chunk_pairs


async def analyze_chunk_changes(similar_chunks: List[Dict], llm):

    # output_parser = PydanticOutputParser(pydantic_object=DocumentChange)
    output_parser = PydanticOutputParser(pydantic_object=ModificationsModel)

    # Prepare prompt for LLM to analyze changes
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are an expert document comparison assistant. "
                "Analyze the following similar chunks and provide the changes in the modified content according to the output format."
                "**Do not give any explanations or apologies**"
                "**Ignore small changes. Only include changes that affect the meaning and value**",
            ),
            (
                "human",
                """Original Content:
{original_content}

Modified Content:
{modified_content}

Output Format:
{format_instructions}
""",
            ),
        ]
    ).partial(format_instructions=output_parser.get_format_instructions())

    # Create chain
    chain = prompt | llm | output_parser

    # Process chunks asynchronously
    tasks = []
    for chunk in similar_chunks:
        task = chain.ainvoke(
            {
                "original_content": chunk["content1"],
                "modified_content": chunk["content2"],
            }
        )
        tasks.append(task)

    # Gather results
    individual_results = await asyncio.gather(*tasks)

    combined_modifications = ModificationsModel(
        deadlines=[],
        changes_by_priority=ChangesByPriority(
            critical=[], high_priority=[], medium_priority=[], low_priority=[]
        ),
        retroactive=[],
        actions=[],
    )

    for result in individual_results:
        combined_modifications.deadlines.extend(result.deadlines or [])

        if result.changes_by_priority:
            combined_modifications.changes_by_priority.critical.extend(
                result.changes_by_priority.critical or []
            )
            combined_modifications.changes_by_priority.high_priority.extend(
                result.changes_by_priority.high_priority or []
            )
            combined_modifications.changes_by_priority.medium_priority.extend(
                result.changes_by_priority.medium_priority or []
            )
            combined_modifications.changes_by_priority.low_priority.extend(
                result.changes_by_priority.low_priority or []
            )

        combined_modifications.retroactive.extend(result.retroactive or [])

        combined_modifications.actions.extend(result.actions or [])

    return combined_modifications


async def generate_diff_using_fuzzy_hash(s3_urls: List[str]):
    # MEMORY OPTIMIZATION: Use LLM manager singleton instead of creating new instance
    llm = llm_manager.get_haiku_model(temperature=0, max_tokens=8000)

    similar_chunks = await compare_documents(s3_urls[0], s3_urls[1])
    modifications = await analyze_chunk_changes(similar_chunks, llm)

    print("Modifications in Fuzzy: ", modifications)

    # all_changes = []
    # all_deadlines = []
    # for analysis in change_analyses:
    #     # all_changes.extend(analysis.changes)
    #     all_changes.extend(analysis)
    #     if analysis.deadlines:
    #         all_deadlines.extend(analysis.deadlines)

    # print("Detected Changes:")
    # for change in all_changes:
    #     print(f"- {change}")

    # if all_deadlines:
    #     print("\nDetected Deadlines:")
    #     for deadline in all_deadlines:
    #         print(f"- {deadline}")

    return modifications
