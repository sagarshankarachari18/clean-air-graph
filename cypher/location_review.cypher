// Review-only provisional evidence. Never interpret it as a verified sensor location.
MATCH p=(s:Sensor {id:$sensor})-[r:CANDIDATE_LOCATED_IN]->(d:District)
OPTIONAL MATCH neighbours=(d)-[:NEIGHBOUR_OF]-(n:District)
RETURN p, neighbours, r.status AS status, r.evidence_year AS evidence_year,
       r.eligible_for_analysis AS eligible_for_analysis, r.limitations AS limitations;
