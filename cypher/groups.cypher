// Prototype only: unbounded simple-path enumeration is expensive for large graphs.
MATCH (e:Episode)-[:IN_DISTRICT]->(d:District)
WHERE e.start <= datetime($at) AND datetime($at) < e.end
WITH collect(DISTINCT d) AS active
UNWIND active AS seed
MATCH p=(seed)-[:NEIGHBOUR_OF*0..]-(member:District)
WHERE all(n IN nodes(p) WHERE n IN active)
WITH seed, min(member.id) AS component
WITH component, collect(DISTINCT seed.id) AS districts
RETURN component,districts ORDER BY component
