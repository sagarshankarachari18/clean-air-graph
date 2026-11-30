MATCH (:District {id:$district})-[:NEIGHBOUR_OF]-(d:District)
RETURN DISTINCT d.id AS district, d.name AS name ORDER BY district
