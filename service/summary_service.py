import os
from langchain_aws import ChatBedrock
from langchain_core.prompts.prompt import PromptTemplate
from langchain_neo4j import Neo4jGraph, GraphCypherQAChain
from langchain.prompts import ChatPromptTemplate
from langchain.schema.output_parser import StrOutputParser

from client.data_source.mongodb import (
    add_modifications_markdown_to_folder_collection,
    add_modifications_markdown_to_notebook_collection,
)
from util.loaders import get_pdf_pages_chunks


# CYPHER_GENERATION_TEMPLATE = """Task:Generate Cypher statement to query a graph database.
# Instructions:
# Use only the provided relationship types and properties in the schema.
# Do not use any other relationship types or properties that are not provided.
# All nodes and relationships should have the following graph_id property: {graphId}.
# Only include relationships that also have the version property with the value: {version}
# Schema:
# {schema}
# Note: Do not include any explanations or apologies in your responses.
# Do not respond to any questions that might ask anything else than for you to construct a Cypher statement.
# Do not include any text except the generated Cypher statement.

# The question is:
# {question}"""

CYPHER_GENERATION_TEMPLATE = """Task:Generate Cypher statement to query a graph database.
Instructions:
All relationships in my graph have two specific properties: graph_id and version.
I want to dynamically filter the relationships based on these two properties and fetch all nodes connected by those relationships.
Each node and relationship may have additional properties which I want to retrieve as well.

Schema:
{schema}

Write a Cypher query that:

- Matches any two nodes connected by a relationship

- Filters relationships by graph_id = {graphId} and version = {version}

- Returns the source node, the relationship, and the target node

- Limits the result to 1000

Example:

Cypher Query:
MATCH (source)-[rel]->(target)
WHERE rel.graph_id = '{graphId}' AND rel.version = '{version}'
RETURN source {{.*}},
       rel {{.*, type: type(rel)}},
       target {{.*}}
LIMIT 1000
"""

CYPHER_GENERATION_PROMPT = PromptTemplate(
    input_variables=["graphId", "version", "schema", "question"],
    template=CYPHER_GENERATION_TEMPLATE,
)

NEO4J_URL = os.getenv("NEO4J_URL", "bolt://localhost:7687")


def generate_document_summary(notebook_id, folder_id, version):
    graph = Neo4jGraph(url=NEO4J_URL, username="neo4j", password="compare123")

    summary_llm = ChatBedrock(
        provider="anthropic",
        model="arn:aws:bedrock:us-east-2:528757829695:inference-profile/us.anthropic.claude-3-5-haiku-20241022-v1:0",
        temperature=0,
        max_tokens=10000,
        region_name="us-east-2",
    )

    # TODO In order to use this chain, you must acknowledge that it can make dangerous requests by setting `allow_dangerous_requests` to `True`.You must narrowly scope the permissions of the database connection to only include necessary permissions. Failure to do so may result in data corruption or loss or reading sensitive data if such data is present in the database.Only use this chain if you understand the risks and have taken the necessary precautions. See https://python.langchain.com/docs/security for more information.
    chain = GraphCypherQAChain.from_llm(
        llm=summary_llm,
        graph=graph,
        verbose=True,
        allow_dangerous_requests=True,
        cypher_prompt=CYPHER_GENERATION_PROMPT,
    )
    print("Chain: ", chain)

    response = chain.invoke(
        {
            "query": "Give me a summary of the document in 1000 words in markdown format",
            "graphId": notebook_id,
            "version": version,
        }
    )
    print("Response: ", response)

    summary = response.get("result")

    # add_modifications_markdown_to_notebook_collection(
    #     notebook_id=notebook_id, key="summary", value=summary
    # )

    # add_modifications_markdown_to_notebook_collection(
    #     notebook_id=notebook_id, key="summary_locked", value=False
    # )

    add_modifications_markdown_to_folder_collection(
        folder_id=folder_id, key="summary", value=summary
    )

    return summary


def generate_summary_of_pdf_pages(document_path, folder_id):
    llm = ChatBedrock(
        provider="anthropic",
        model="arn:aws:bedrock:us-east-2:528757829695:inference-profile/us.anthropic.claude-3-7-sonnet-20250219-v1:0",
        temperature=0,
        max_tokens=10000,
        region_name="us-east-2",
    )

    # Get document chunks
    document_chunks = get_pdf_pages_chunks(document_path)

    # Combine chunk contents
    full_text = " ".join([chunk.page_content for chunk in document_chunks])

    # Create a prompt for summarization
    summary_prompt = ChatPromptTemplate.from_template(
        "Provide a comprehensive and concise summary of the following document."
        "Highlight the key points, main arguments, and most important information."
        """Your summary can include:
        - Document purpose and scope
        - Key policies, rules, and requirements
        - Important processes and procedures
        - Standards, criteria, and thresholds
        - Roles, responsibilities, and authorities
        - Timelines, deadlines, and effective dates
        - Exceptions, exemptions, and special conditions
        - Definitions of critical terms and concepts
        - Relationships to other policies or regulations

        Present the summary in a clear, organized manner that allows readers to quickly understand the document's complete content and significance."""
        "\n\n{text}"
    )

    # Create an output parser
    output_parser = StrOutputParser()

    # Create a summarization chain
    summary_chain = summary_prompt | llm | output_parser

    # Generate summary
    try:
        summary = summary_chain.invoke({"text": full_text})
        print("Summary: ", summary)
        add_modifications_markdown_to_folder_collection(
            folder_id=folder_id, key="summary", value=summary
        )

        return summary
    except Exception as e:
        print(f"Error generating summary: {e}")
        return "Unable to generate summary."
