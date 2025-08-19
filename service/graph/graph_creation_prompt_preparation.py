from service.graph.neo4j_schema_list import Neo4JListClient
from langchain.prompts import PromptTemplate


def get_existing_graph_context(graph_id, version):
    # Only retrieve existing context for v2
    if version != "v2":
        return {"existing_entities": [], "existing_relationships": []}

    neo4j_client = Neo4JListClient()
    try:
        existing_entities = neo4j_client.get_entities_by_graph_id(graph_id)
        existing_relationships = neo4j_client.get_relationships_by_graph_id(graph_id)

        return {
            "existing_entities": existing_entities,
            "existing_relationships": existing_relationships,
        }
    finally:
        neo4j_client.close()


graph_construction_prompt = PromptTemplate(
    template=(
        "Extract entities, relationships, and attributes from the following text and normalize it in order to create a knowledge graph.\n\n"
        "1. **Reuse existing relationship types** from the context below exactly as they appear.\n"
        "2. **Reuse existing entity names** from the context below exactly as they appear.\n"
        "3. If a relationship is semantically similar but worded differently, MAP it to the existing type.\n"
        "4. **Never invent new relationship types** unless the relationship is truly novel.\n"
        "5. For entities that exist across versions, append version tags (e.g., 'Policy (v1)', 'Policy (v2)').\n\n"
        "=== BAD vs GOOD EXAMPLES ===\n"
        "Bad (inconsistent):\n"
        "- New: 'Employee must_comply_with Policy'\n"
        "- Existing: 'Employee requires_compliance Policy'\n"
        "Good (reused):\n"
        "- New: 'Employee requires_compliance Policy'\n"
        "- Existing: 'Employee requires_compliance Policy'\n"
        "=== EXTRACTION GUIDELINES ===\n"
        "1. Capture only important entities for an organization:\n"
        "   - People, organizations, documents, timeframes, actions\n"
        "2. Extract FULL relationship details:\n"
        "   - Source entity\n"
        "   - Target entity\n"
        "   - Relationship type (must match existing types when possible)\n"
        "   - Additional metadata/attributes\n"
        "3. Pay special attention to:\n"
        "   - Temporal constraints (time periods, deadlines)\n"
        "   - Conditions and actions\n"
        "   - Specific roles and responsibilities\n\n"
        # "=== EXAMPLES ===\n"
        # "- Entities: 'Auditor', 'Auditee', 'Audit Report (v1)'\n"
        # "- Relationships: 'agrees_to', 'must_fix'\n"
        # "- Attributes: '15 days', 'non-conformance'\n\n"
        "**Do not hallucinate. Only extract what is explicitly stated in the text.**\n\n"
        # "Existing Context:\n{existing_context}\n\n"
        "Text:\n{chunk}\n\n"
        "Respond in this JSON format:\n{format_instructions}"
    ),
    input_variables=["chunk", "format_instructions", "existing_context"],
)


def prepare_graph_construction_prompt(chunk, graph_id, version, format_instructions):
    # Retrieve existing graph context
    graph_context = get_existing_graph_context(graph_id, version)

    # Prepare existing context string
    if version == "v2" and (
        graph_context["existing_entities"] or graph_context["existing_relationships"]
    ):
        # existing_context = (
        #     "Existing Context:\n"
        #     f"- Existing Entities: {graph_context['existing_entities']}\n"
        #     f"- Existing Relationship Types: {graph_context['existing_relationships']}\n\n"
        #     "Guidelines for Existing Context:\n"
        #     "1. If similar entities and relationships exist, consider them as potential matches before creating new ones\n"
        #     "2. **Do not create new entity names and relationship types unless it is not in the existing context**\n\n"
        # )
        existing_context = (
            "Existing Context:\n"
            f"- Existing Entities: {graph_context['existing_entities']}\n"
            f"- Existing Relationship Types: {graph_context['existing_relationships']}\n\n"
        )
    else:
        existing_context = ""

    # Format the prompt
    return graph_construction_prompt.format(
        chunk=chunk,
        format_instructions=format_instructions,
        existing_context=existing_context,
    )
