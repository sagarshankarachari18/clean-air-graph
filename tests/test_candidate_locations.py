import csv
import unittest
from pathlib import Path

from src.graph.model import normalize_candidate_mapping


class CandidateLocationTests(unittest.TestCase):
    def row(self):
        return dict(sensor_id='EEA:test',station_id='station',district_id='district',
                    latitude='56.95',longitude='24.10',boundary_distance_m='180',
                    evidence_year='2021',evidence_source='SYNTHETIC test evidence',
                    limitations='SYNTHETIC: datum and full-period validity unconfirmed')

    def test_replay_identity_and_provisional_status(self):
        row=self.row()
        a=normalize_candidate_mapping(row)
        b=normalize_candidate_mapping(dict(row,latitude=56.95,longitude=24.1,eligible_for_analysis=True,status='verified'))
        self.assertEqual(a['id'],b['id'])
        self.assertEqual(b['status'],'provisional')
        self.assertIs(b['eligible_for_analysis'],False)

    def test_invalid_or_unexplained_evidence_rejected(self):
        for patch in [dict(latitude='nan'),dict(longitude=181),dict(boundary_distance_m=-1),
                      dict(evidence_year=1800),dict(limitations=''),dict(station_id='')]:
            with self.assertRaises(ValueError):normalize_candidate_mapping(dict(self.row(),**patch))

    def test_checked_in_candidate_uses_exact_daily_station(self):
        root=Path(__file__).resolve().parents[1]
        with open(root/'data/processed/geography/candidate_mappings.csv') as f:
            records=[normalize_candidate_mapping(r) for r in csv.DictReader(f)]
        with open(root/'data/processed/latvia_pm25_metadata.csv') as f:
            metadata={'EEA:LV/'+r['SamplingPoint']:r['AirQualityStation'] for r in csv.DictReader(f)}
        self.assertEqual(len(records),1)
        candidate=records[0]
        self.assertEqual(metadata[candidate['sensor_id']],candidate['station_id'])
        self.assertTrue(candidate['sensor_id'].endswith('_100'))
        self.assertEqual(candidate['district_id'],'GEO_RIGA:centrs')
        # Candidate CSV cannot accidentally enter the verified geography importer.
        from src.graph.__main__ import csv_rows
        with self.assertRaises(ValueError):
            csv_rows(root/'data/processed/geography/candidate_mappings.csv', ['sensor_id','district_id','provenance'])
        # The provisional EEA candidate is never a verified mapping (Sensor.Community ones may be).
        with open(root/'data/processed/geography/mappings.csv') as f:
            verified={r['sensor_id'] for r in csv.DictReader(f)}
        self.assertNotIn(candidate['sensor_id'],verified)
        self.assertFalse(any(s.startswith('EEA:') for s in verified))
