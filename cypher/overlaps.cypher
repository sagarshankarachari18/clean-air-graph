// Sensor-level overlap, canonical district ordering; DISTINCT removes repeated paths.
MATCH (a:District)-[:NEIGHBOUR_OF]-(b:District),
      (x:Episode)-[:IN_DISTRICT]->(a), (y:Episode)-[:IN_DISTRICT]->(b)
WHERE a.id < b.id AND x.start < y.end AND y.start < x.end
WITH a,b,x,y,
 CASE WHEN x.start > y.start THEN x.start ELSE y.start END AS lo,
 CASE WHEN x.end < y.end THEN x.end ELSE y.end END AS hi
WHERE lo < datetime($to) AND hi > datetime($from)
WITH a,b,x,y,
 CASE WHEN lo > datetime($from) THEN lo ELSE datetime($from) END AS start,
 CASE WHEN hi < datetime($to) THEN hi ELSE datetime($to) END AS end
RETURN DISTINCT a.id AS district_a,b.id AS district_b,
 x.sensor_id AS sensor_a,y.sensor_id AS sensor_b,start,end,
 duration.inSeconds(start,end).seconds AS seconds
ORDER BY district_a,district_b,start
