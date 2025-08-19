import os
from neo4j import GraphDatabase


class Neo4JListClient:
    def __init__(self):
        NEO4J_URL = os.getenv("NEO4J_URL", "bolt://localhost:7687")
        self.driver = GraphDatabase.driver(NEO4J_URL, auth=("neo4j", "compare123"))

    def close(self):
        self.driver.close()

    def get_entities_by_graph_id(self, graph_id):
        query = "MATCH (n) WHERE n.graph_id = $graph_id AND n.name IS NOT NULL RETURN DISTINCT(n.name) AS name, n.graph_id AS graph_id"
        with self.driver.session() as session:
            result = session.run(query, graph_id=graph_id)
            return [record["name"] for record in result]

    def get_relationships_by_graph_id(self, graph_id):
        query = "MATCH ()-[r]->() WHERE r.graph_id = $graph_id AND type(r) IS NOT NULL RETURN DISTINCT(type(r)) AS relationship_type, r.graph_id AS graph_id"
        with self.driver.session() as session:
            result = session.run(query, graph_id=graph_id)
            return [record["relationship_type"] for record in result]
