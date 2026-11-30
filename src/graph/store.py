"""Serialized prototype writes; revisions and current observations commit together."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .model import digest, episodes, revision_status

ROOT = Path(__file__).resolve().parents[2]


def lock(tx):
    tx.run("MERGE (p:Pipeline {id:'clean-air'}) SET p.lock=coalesce(p.lock,0)+1").consume()


def invalidate(tx):
    tx.run('MATCH (e:Episode {method:$method}) DETACH DELETE e', method='rolling24-v1').consume()
    tx.run("MATCH (p:Pipeline {id:'clean-air'}) SET p.episodes_dirty=true").consume()


def ingest_batch(tx, rows):
    lock(tx)
    counts = Counter()
    changed = False
    now = datetime.now(timezone.utc).isoformat()
    for row in rows:
        found = tx.run('''OPTIONAL MATCH (o:Observation {id:$id})
            OPTIONAL MATCH (r:ObservationRevision {id:$rid})
            RETURN properties(o) AS current, r.fingerprint AS historical''',
            id=row['id'], rid=row['revision_id']).single()
        status = revision_status(found['current'], row, found['historical'])
        counts[status] += 1
        if status == 'conflicting':
            continue
        props = dict(row, ingested_at=now)
        tx.run('''MERGE (s:Sensor {id:$sensor})
            ON CREATE SET s.source=$source, s.sampling_point=$point, s.station_id=$station
            MERGE (r:ObservationRevision {id:$rid})
            ON CREATE SET r += $revision_props
            MERGE (o:Observation {id:$id})
            MERGE (s)-[:OBSERVED]->(o)
            MERGE (o)-[:HAS_REVISION]->(r)''', sensor=row['sensor_id'],
            source=row['source'], point=row['sampling_point'], station=row['station_id'],
            rid=row['revision_id'], revision_props={k:v for k,v in props.items() if k != 'id'},
            id=row['id']).consume()
        if status in ('imported', 'updated'):
            tx.run('''MATCH (o:Observation {id:$id}) SET o += $props,
                o.start=datetime($start), o.end=datetime($end)''',
                id=row['id'], props=props, start=row['start'], end=row['end']).consume()
            changed = True
    if changed:
        invalidate(tx)
    return counts


def rebuild(tx):
    lock(tx)
    records = tx.run('''MATCH (s:Sensor)-[:OBSERVED]->(o:Observation)
        WHERE o.agg='hour' RETURN s.id AS sensor, properties(o) AS row
        ORDER BY sensor, o.start''')
    grouped = {}
    for record in records:
        row = dict(record['row'])
        row['start'] = row['start'].to_native()
        grouped.setdefault(record['sensor'], []).append(row)
    invalidate(tx)
    count = 0
    for sensor, rows in grouped.items():
        for episode in episodes(rows):
            start, end = episode['start'].isoformat(), episode['end'].isoformat()
            tx.run('''MATCH (s:Sensor {id:$sensor})
                MERGE (e:Episode {id:$id})
                SET e.start=datetime($start), e.end=datetime($end),
                    e.method='rolling24-v1', e.threshold=15.0, e.sensor_id=$sensor
                MERGE (s)-[:HAS_EPISODE]->(e)
                WITH s,e OPTIONAL MATCH (s)-[:LOCATED_IN]->(d:District)
                FOREACH (_ IN CASE WHEN d IS NULL THEN [] ELSE [1] END |
                    MERGE (e)-[:IN_DISTRICT]->(d))''', sensor=sensor,
                id=digest(['rolling24-v1', sensor, start, end]), start=start, end=end).consume()
            count += 1
    tx.run("MATCH (p:Pipeline {id:'clean-air'}) SET p.episodes_dirty=false").consume()
    return count


def geography(tx, districts, mappings, edges):
    lock(tx)
    for d in districts:
        tx.run('MERGE (d:District {id:$id}) SET d.name=$name, d.provenance=$provenance', **d).consume()
    for m in mappings:
        exists = tx.run('''MATCH (s:Sensor {id:$sensor_id}), (d:District {id:$district_id})
            RETURN s.id AS id''', **m).single()
        if not exists:
            raise ValueError('mapping requires existing sensor and district: ' + str(m))
        tx.run('''MATCH (s:Sensor {id:$sensor_id})-[r:LOCATED_IN]->() DELETE r''', **m).consume()
        tx.run('''MATCH (s:Sensor {id:$sensor_id}), (d:District {id:$district_id})
            MERGE (s)-[r:LOCATED_IN]->(d) SET r.provenance=$provenance''', **m).consume()
    for e in edges:
        exists = tx.run('MATCH (a:District {id:$a}), (b:District {id:$b}) RETURN a.id', **e).single()
        if not exists:
            raise ValueError('unknown adjacency endpoint')
        tx.run('''MATCH (a:District {id:$a}), (b:District {id:$b})
            MERGE (a)-[r:NEIGHBOUR_OF]->(b) SET r.shared_border_m=$shared_border_m''', **e).consume()
    invalidate(tx)


def candidate_locations(tx, mappings):
    """Persist review evidence without changing verified locations or episodes."""
    lock(tx)
    for mapping in mappings:
        known = tx.run('''MATCH (s:Sensor {id:$sensor_id}), (d:District {id:$district_id})
            RETURN s.station_id AS station''', **mapping).single()
        if not known or not known['station'] or known['station'] != mapping['station_id']:
            raise ValueError('candidate requires an existing district and exact known sensor/station association')
        tx.run('''MATCH (s:Sensor {id:$sensor_id}), (d:District {id:$district_id})
            MERGE (s)-[r:CANDIDATE_LOCATED_IN {id:$id}]->(d)
            ON CREATE SET r.created_at=datetime()
            SET r += $properties''', **mapping, properties=mapping).consume()
    return len(mappings)
