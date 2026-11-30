// Independent raw calculation, one sensor. Returns qualifying hourly intervals.
MATCH (s:Sensor {id:$sensor})-[:OBSERVED]->(o:Observation)
WHERE o.agg='hour' AND o.start >= datetime($from) AND o.start < datetime($to)
MATCH (s)-[:OBSERVED]->(w:Observation)
WHERE w.agg='hour' AND w.start >= o.start-duration('PT23H') AND w.start <= o.start
WITH o,count(w) AS coverage,count(CASE WHEN w.valid THEN 1 END) AS valid,
 avg(w.value) AS mean
// Same 6-decimal rounding as model.episodes(): avg() can return 15.000000000000002 for an exact 15.0 mean.
WHERE coverage=24 AND valid=24 AND round(mean,6)>15
RETURN o.start AS start,o.start+duration('PT1H') AS end,mean ORDER BY start
