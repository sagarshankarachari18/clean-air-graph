"""Opt-in real tests using a disposable container or a separate Desktop database.

RUN_NEO4J_INTEGRATION=1 python -m unittest tests.test_neo4j_integration -v
Docker never uses developer credentials. Desktop uses configured credentials only
to create and drop a uniquely named test database; existing databases stay untouched.
"""
import os
import shutil
import subprocess
import time
import unittest
import uuid
from pathlib import Path

from src.graph.model import normalize, neighbour_pairs
from tests.make_demo import rows


@unittest.skipUnless(os.getenv('RUN_NEO4J_INTEGRATION') == '1' or
                     os.getenv('RUN_NEO4J_DESKTOP_INTEGRATION') == '1',
                     'opt-in disposable Neo4j integration')
class Neo4jIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from neo4j import GraphDatabase
        cls.desktop = os.getenv('RUN_NEO4J_DESKTOP_INTEGRATION') == '1'
        cls.name = 'cleanairtest' + uuid.uuid4().hex
        cls.driver = None
        cls.created = False
        cls.database = cls.name if cls.desktop else 'neo4j'
        cls.addClassCleanup(cls.cleanup)
        if cls.desktop:
            cls.driver = GraphDatabase.driver(os.environ['NEO4J_URI'],
                auth=(os.getenv('NEO4J_USER','neo4j'),os.environ['NEO4J_PASSWORD']))
            with cls.driver.session(database='system') as session:
                session.run(f'CREATE DATABASE `{cls.name}` WAIT 30 SECONDS').consume()
                cls.created = True
        else:
            if not shutil.which('docker'):
                raise unittest.SkipTest('Docker executable unavailable')
            cls.password = uuid.uuid4().hex
            subprocess.run(['docker','run','--detach','--name',cls.name,
                            '-p','127.0.0.1::7687','-e','NEO4J_AUTH=neo4j/'+cls.password,
                            'neo4j:5.26.34-community'],check=True,capture_output=True)
            cls.created = True
            port = subprocess.check_output(['docker','port',cls.name,'7687/tcp'],text=True).strip().split(':')[-1]
            cls.driver = GraphDatabase.driver('bolt://127.0.0.1:'+port,auth=('neo4j',cls.password))
        # Neo4j in Docker Desktop can take ~25 s to accept Bolt connections; allow up to 120 s.
        for attempt in range(240):
            try:
                cls.driver.verify_connectivity()
                with cls.driver.session(database=cls.database) as session:
                    session.run('RETURN 1').consume()
                break
            except Exception:
                if attempt == 239: raise
                time.sleep(0.5)
        from src.graph.store import ROOT
        with cls.driver.session(database=cls.database) as s:
            for statement in (ROOT/'cypher/schema.cypher').read_text().split(';'):
                if statement.strip(): s.run(statement).consume()

    @classmethod
    def cleanup(cls):
        try:
            if cls.created and cls.desktop:
                # Only the randomly named database this test successfully created.
                with cls.driver.session(database='system') as session:
                    session.run(f'DROP DATABASE `{cls.name}` IF EXISTS DESTROY DATA WAIT 30 SECONDS').consume()
            elif cls.created:
                subprocess.run(['docker','rm','--force','--volumes',cls.name],capture_output=True)
        finally:
            if cls.driver: cls.driver.close()

    def test_real_graph_lifecycle_and_queries(self):
        from src.graph.store import ingest_batch, rebuild, geography, ROOT
        data = [normalize(r,1) for r in rows()+rows('SYNTHETIC/B')]
        with self.driver.session(database=self.database) as s:
            def ingest(r): return s.execute_write(ingest_batch,r)
            def counts():
                return tuple(s.run('MATCH (n) RETURN count(n) AS n').single()) + tuple(
                    s.run('MATCH ()-[r]->() RETURN count(r) AS r').single())
            self.assertEqual(ingest(data)['imported'],96)
            self.assertEqual(s.run('MATCH (r:ObservationRevision) WHERE r.id <> r.revision_id RETURN count(r) AS n').single()['n'],0)
            before = counts()
            for _ in range(2):
                self.assertEqual(ingest(data)['unchanged'],96)
                self.assertEqual(counts(),before)
            self.assertEqual(s.run('MATCH (:ObservationRevision) RETURN count(*) AS n').single()['n'],96)
            corrected = normalize(dict(rows()[0],Value=30),2)
            self.assertEqual(ingest([corrected])['updated'],1)
            self.assertEqual(ingest([data[0]])['stale'],1)
            self.assertEqual(ingest([normalize(dict(rows()[0],Value=31),2)])['conflicting'],1)
            self.assertEqual(s.run('MATCH (o:Observation {id:$id}) RETURN o.value AS v',id=data[0]['id']).single()['v'],30)
            # Restore original numeric value under a newer ordered revision.
            ingest([normalize(rows()[0],3)])
            district_rows = [dict(id='synthetic:'+x,name=x,provenance='SYNTHETIC') for x in ['A','B']]
            mappings = [dict(sensor_id='EEA:SYNTHETIC/'+x,district_id='synthetic:'+x,provenance='SYNTHETIC') for x in ['A','B']]
            edges = neighbour_pairs([dict(district_a='synthetic:B',district_b='synthetic:A')])
            for _ in range(2): s.execute_write(geography,district_rows,mappings,edges)
            self.assertEqual(s.run('MATCH ()-[:NEIGHBOUR_OF]->() RETURN count(*) AS n').single()['n'],1)
            self.assertEqual(s.execute_write(rebuild),2)
            params = dict(district='synthetic:A',sensor='EEA:SYNTHETIC/A',
                          **{'from':'2025-01-01T00:00Z','to':'2025-01-04T00:00Z'},at='2025-01-02T00:00Z')
            expected = {'episodes':1,'neighbours':1,'overlaps':1,'active':2,'groups':1,'raw_rolling':25}
            for name,n in expected.items():
                result = s.run((ROOT/('cypher/'+name+'.cypher')).read_text(),**params).data()
                self.assertEqual(len(result),n,name)
            # Half-open touching endpoints in the actual overlap query.
            s.run("MATCH (e:Episode {sensor_id:'EEA:SYNTHETIC/B'}) SET e.start=datetime('2025-01-03T00:00Z'), e.end=datetime('2025-01-03T01:00Z')").consume()
            self.assertEqual(s.run((ROOT/'cypher/overlaps.cypher').read_text(),**params).data(),[])
            s.execute_write(rebuild)
            # Invalidation destroys derived cache immediately, then recomputes affected windows.
            invalid = normalize(dict(rows()[30],Validity=-1),2)
            ingest([invalid])
            self.assertEqual(s.run('MATCH (e:Episode) RETURN count(e) AS n').single()['n'],0)
            self.assertEqual(s.execute_write(rebuild),2)
            raw = s.run((ROOT/'cypher/raw_rolling.cypher').read_text(),**params).data()
            self.assertEqual(len(raw),7)
            # A late restoration joins the rolling coverage again.
            ingest([normalize(rows()[30],3)])
            self.assertEqual(s.execute_write(rebuild),2)
            self.assertEqual(len(s.run((ROOT/'cypher/raw_rolling.cypher').read_text(),**params).data()),25)
            # Complete removal for one sensor; independent sensor survives.
            ingest([normalize(dict(r,Value=15),4) for r in rows()])
            self.assertEqual(s.execute_write(rebuild),1)
            # Genuine late arrival splits and then merges an 80-hour series.
            long_rows = rows('SYNTHETIC/C',hours=80)
            ingest([normalize(r,1) for i,r in enumerate(long_rows) if i != 35])
            self.assertEqual(s.execute_write(rebuild),3)
            ingest([normalize(long_rows[35],1)])
            self.assertEqual(s.execute_write(rebuild),2)
            ingest([normalize(dict(long_rows[35],Validity=-1),2)])
            self.assertEqual(s.execute_write(rebuild),3)
            # Daily records are stored independently and never affect hourly coverage.
            daily = normalize(dict(rows()[0],AggType='day',End='2025-01-02T00:00Z'),1)
            self.assertEqual(ingest([daily])['imported'],1)
            self.assertEqual(s.execute_write(rebuild),3)

            # Provisional locations are visible evidence, never analytical locations.
            from src.graph.model import normalize_candidate_mapping
            from src.graph.store import candidate_locations
            review_point = 'SYNTHETIC/REVIEW'
            ingest([normalize(r,1,metadata={review_point:'SYNTHETIC-STATION'})
                    for r in rows(review_point)])
            self.assertEqual(s.execute_write(rebuild),4)
            candidate = normalize_candidate_mapping(dict(
                sensor_id='EEA:'+review_point,station_id='SYNTHETIC-STATION',
                district_id='synthetic:A',longitude=24.1,latitude=56.95,
                evidence_year=2021,boundary_distance_m=180,
                evidence_source='SYNTHETIC test evidence',limitations='SYNTHETIC provisional location'))
            self.assertEqual(s.execute_write(candidate_locations,[candidate]),1)
            snapshot = counts()
            created = s.run('MATCH ()-[r:CANDIDATE_LOCATED_IN]->() RETURN r.created_at AS t').single()['t']
            self.assertEqual(s.execute_write(candidate_locations,[candidate]),1)
            self.assertEqual(counts(),snapshot)
            self.assertEqual(s.run('MATCH ()-[r:CANDIDATE_LOCATED_IN]->() RETURN r.created_at AS t').single()['t'],created)
            review = s.run((ROOT/'cypher/location_review.cypher').read_text(),sensor='EEA:'+review_point).data()
            self.assertEqual(len(review),1)
            self.assertEqual(review[0]['status'],'provisional')
            self.assertFalse(review[0]['eligible_for_analysis'])
            self.assertEqual(s.execute_write(rebuild),4)
            self.assertEqual(s.run('MATCH (:Sensor {id:$id})-[:LOCATED_IN]->() RETURN count(*) AS n',id='EEA:'+review_point).single()['n'],0)
            self.assertEqual(s.run('MATCH (:Sensor {id:$id})-[:HAS_EPISODE]->(:Episode)-[:IN_DISTRICT]->() RETURN count(*) AS n',id='EEA:'+review_point).single()['n'],0)
            # A known observation alone cannot justify a station association.
            with self.assertRaises(ValueError):
                s.execute_write(candidate_locations,[dict(candidate,sensor_id='EEA:SYNTHETIC/A')])
            self.assertEqual(s.run('MATCH ()-[r:CANDIDATE_LOCATED_IN]->() RETURN count(r) AS n').single()['n'],1)
