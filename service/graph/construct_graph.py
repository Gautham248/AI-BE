import asyncio
import logging
import os
from typing import Any, Dict, List, Optional
from langchain.prompts import PromptTemplate
from langchain.output_parsers import PydanticOutputParser
from langchain_aws import ChatBedrock
# MEMORY OPTIMIZATION: Import LLM manager for singleton pattern
from util.llm_manager import llm_manager
from langchain.schema import HumanMessage
from neo4j import AsyncGraphDatabase, GraphDatabase
from tenacity import retry, wait_random_exponential, stop_after_attempt

from pydantic import BaseModel, Field


# graph_construction_prompt = PromptTemplate(
#     template=(
#         "Extract entities and relationships from the following text for a knowledge graph.\n\n"
#         "Each entity should have a name and a type.\n"
#         "Each relationship should have a source, target, and relationship (the name of the relationship type).\n\n"
#         "*Extract as much information as possible*"
#         "Text:\n{chunk}\n\n"
#         "Respond in this JSON format:\n{format_instructions}"
#     ),
#     input_variables=["chunk", "format_instructions"],
# )
graph_construction_prompt = PromptTemplate(
    template=(
        "Perform a detailed, comprehensive extraction of entities, relationships, and attributes from the following text for a knowledge graph.\n\n"
        "Requirements for extraction:\n"
        "1. Capture ALL entities (people, organizations, documents, timeframes, actions)\n"
        "2. Extract FULL relationship details, including:\n"
        "   - Source entity\n"
        "   - Target entity\n"
        "   - Relationship type\n"
        "   - Additional metadata/attributes\n"
        "3. Pay special attention to:\n"
        "   - Temporal constraints (time periods, deadlines)\n"
        "   - Conditions and actions\n"
        "   - Specific roles and responsibilities\n\n"
        "Example extraction for your text should include:\n"
        "- Entities like 'Auditor', 'Auditee', 'Audit Report'\n"
        "- Relationships like 'agrees_to', 'must_fix'\n"
        "- Attributes like '15 days', '20 days', 'non-conformance', 'observations'\n\n"
        "Text:\n{chunk}\n\n"
        "Respond in this JSON format:\n{format_instructions}"
    ),
    input_variables=["chunk", "format_instructions"],
)


# class Entity(BaseModel):
#     name: str
#     type: str


# class Relationship(BaseModel):
#     source: str = Field(..., description="The source entity")
#     target: str = Field(..., description="The target entity")
#     relationship: str = Field(
#         ...,
#         description="The type of relationship between source and target entities, expressed in uppercase with underscores instead of spaces.",
#     )


# class GraphChunk(BaseModel):
#     entities: List[Entity]
#     relationships: List[Relationship]


class Entity(BaseModel):
    name: str
    type: str
    attributes: Optional[Dict[str, Any]] = Field(
        default_factory=dict, description="Additional metadata about the entity"
    )


class Relationship(BaseModel):
    source: str = Field(..., description="The source entity")
    target: str = Field(..., description="The target entity")
    relationship: str = Field(
        ...,
        description="The type of relationship between source and target entities, expressed in uppercase with underscores instead of spaces.",
    )
    attributes: Optional[Dict[str, Any]] = Field(
        default_factory=dict, description="Additional metadata about the relationship"
    )


class GraphChunk(BaseModel):
    entities: List[Entity]
    relationships: List[Relationship]


# TODO Use langchain to create graph.


graph_construction_parser = PydanticOutputParser(pydantic_object=GraphChunk)

# MEMORY OPTIMIZATION: Use LLM manager singleton instead of creating new instance
# This prevents duplicate model loading and reduces memory usage
graph_construction_llm = llm_manager.get_haiku_model(temperature=0, max_tokens=3000)

NEO4J_URL = os.getenv("NEO4J_URL", "bolt://localhost:7687")

driver = GraphDatabase.driver(NEO4J_URL, auth=("neo4j", "compare123"))

# MEMORY OPTIMIZATION: Reduced semaphore from 5 to 2 to limit concurrent processing
# This reduces memory pressure from parallel LLM calls and graph operations
graph_construction_semaphore = asyncio.Semaphore(2)


# def create_entities_and_relations(tx, version, entities, relationships, notebook_id):
#     for entity in entities:
#         tx.run(
#             """
#             MERGE (e:Entity {name: $name, graph_id: $graph_id})
#             SET e.type = $type
#             MERGE (d:Document {version: $doc_version, graph_id: $graph_id})
#             MERGE (e)-[:APPEARS_IN {version: $doc_version, graph_id: $graph_id}]->(d)
#             """,
#             name=entity.name,
#             type=entity.type,
#             doc_version=version,
#             graph_id=notebook_id,
#         )
#     for rel in relationships:
#         rel_type = rel.relationship.strip().replace(" ", "_").upper()
#         cypher = f"""
#             MATCH (a:Entity {{name: $source, graph_id: $graph_id}}),
#                 (b:Entity {{name: $target, graph_id: $graph_id}})
#             MERGE (a)-[r:{rel_type} {{version: $doc_version, graph_id: $graph_id}}]->(b)
#             """
#         tx.run(
#             cypher,
#             source=rel.source,
#             target=rel.target,
#             doc_version=version,
#             graph_id=notebook_id,
#         )


def create_entities_and_relations(tx, version, entities, relationships, notebook_id):
    for entity in entities:
        # Flatten attributes to primitive types
        flattened_attributes = {}
        if entity.attributes:
            for key, value in entity.attributes.items():
                if isinstance(value, (str, int, float, bool)):
                    flattened_attributes[key] = value
                else:
                    flattened_attributes[key] = str(value)

        tx.run(
            """
            MERGE (e:Entity {name: $name, graph_id: $graph_id})
            SET e.type = $type
            SET e += $attributes
            MERGE (d:Document {version: $doc_version, graph_id: $graph_id})
            MERGE (e)-[:APPEARS_IN {version: $doc_version, graph_id: $graph_id}]->(d)
            """,
            name=entity.name,
            type=entity.type,
            attributes=flattened_attributes,
            doc_version=version,
            graph_id=notebook_id,
        )

    for rel in relationships:
        # Flatten relationship attributes
        flattened_rel_attributes = {}
        if rel.attributes:
            for key, value in rel.attributes.items():
                if isinstance(value, (str, int, float, bool)):
                    flattened_rel_attributes[key] = value
                else:
                    flattened_rel_attributes[key] = str(value)

        rel_type = rel.relationship.strip().replace(" ", "_").upper()
        cypher = f"""
            MATCH (a:Entity {{name: $source, graph_id: $graph_id}}),
                (b:Entity {{name: $target, graph_id: $graph_id}})
            MERGE (a)-[r:{rel_type} {{
                version: $doc_version, 
                graph_id: $graph_id
            }}]->(b)
            SET r += $rel_attributes
            """
        tx.run(
            cypher,
            source=rel.source,
            target=rel.target,
            doc_version=version,
            graph_id=notebook_id,
            rel_attributes=flattened_rel_attributes,
        )


@retry(wait=wait_random_exponential(min=1, max=10), stop=stop_after_attempt(3))
async def process_chunk(doc, prompt, parser, llm, driver, version, notebook_id):
    async with graph_construction_semaphore:
        try:
            text = doc.page_content
            print("\n\n#################")
            print("PDF CHUNK TEXT: ", text)
            _prompt = prompt.format(
                chunk=text,
                format_instructions=graph_construction_parser.get_format_instructions(),
            )
            print("HERE: ", _prompt)
            response = await llm.ainvoke([HumanMessage(content=_prompt)])
            print(
                "\n=== LLM Raw Response ===\n",
                response.content,
                "\n========================\n",
            )
            parsed = parser.parse(response.content)

            # Write to Neo4j
            with driver.session() as session:
                session.execute_write(
                    create_entities_and_relations,
                    version,
                    parsed.entities,
                    parsed.relationships,
                    notebook_id,
                )

            logging.info("Graph updated for one chunk.")
        except Exception as e:
            logging.warning(f"Error processing chunk: {e}")
            raise


async def create_graph(doc_chunks, version, notebook_id):
    with driver.session() as session:
        session.run("MERGE (d:Document {version: $doc_version})", doc_version=version)
    tasks = [
        process_chunk(
            doc_chunk,
            graph_construction_prompt,
            graph_construction_parser,
            graph_construction_llm,
            driver,
            version,
            notebook_id,
        )
        for doc_chunk in doc_chunks
    ]
    await asyncio.gather(*tasks, return_exceptions=True)
