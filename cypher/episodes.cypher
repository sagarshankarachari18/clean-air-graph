// Sensor-level episodes intersecting [from,to).
MATCH (e:Episode)-[:IN_DISTRICT]->(d:District {id:$district})
WHERE e.start < datetime($to) AND e.end > datetime($from)
RETURN d.id AS district, e.sensor_id AS sensor, e.start AS start, e.end AS end
ORDER BY start, sensor
