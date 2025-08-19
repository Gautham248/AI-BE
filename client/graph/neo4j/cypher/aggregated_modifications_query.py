modifications_query = """
    CALL {
MATCH (a:Entity)-[r]->(b:Entity)
WHERE r.version = 'v2'
AND r.graph_id = $graph_id
AND NOT EXISTS {
MATCH (a2:Entity)-[r2]->(b2:Entity)
WHERE r2.version = 'v1'
AND r2.graph_id = $graph_id
AND a.name = a2.name AND b.name = b2.name
AND type(r) = type(r2)
}
RETURN 'ADDED' AS change_type, 
       a.name AS source, 
       type(r) AS relationship, 
       b.name AS target,
       properties(r) AS relationship_attributes,
       properties(a) AS source_attributes,
       properties(b) AS target_attributes
UNION ALL
MATCH (a:Entity)-[r]->(b:Entity)
WHERE r.version = 'v1'
AND r.graph_id = $graph_id
AND NOT EXISTS {
MATCH (a2:Entity)-[r2]->(b2:Entity)
WHERE r2.version = 'v2'
AND r2.graph_id = $graph_id
AND a.name = a2.name AND b.name = b2.name
AND type(r) = type(r2)
}
RETURN 'REMOVED' AS change_type, 
        a.name AS source, 
        type(r) AS relationship, 
        b.name AS target,
        properties(r) AS relationship_attributes,
        properties(a) AS source_attributes,
        properties(b) AS target_attributes
}
RETURN
source,
collect({
    change_type: change_type,
    relationship: relationship,
    target: target,
    relationship_attributes: relationship_attributes,
    source_attributes: source_attributes,
    target_attributes: target_attributes
}) AS changes
ORDER BY source
    """
