MATCH (e:Episode)-[:IN_DISTRICT]->(d:District)
WHERE e.start <= datetime($at) AND datetime($at) < e.end
RETURN DISTINCT d.id AS district,d.name AS name ORDER BY district
