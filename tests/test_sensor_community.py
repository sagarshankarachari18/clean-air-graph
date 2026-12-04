"""Offline tests for Sensor.Community conversion and source-aware ids."""
import unittest

import pandas as pd

from src.graph.model import episodes, normalize
from src.graph.sensor_community import to_eea_rows
from tests.make_demo import rows


def hourly(n=30, value=20.0):
    hours = pd.date_range('2026-11-01', periods=n, freq='h')
    return pd.DataFrame(dict(sensor_id=19119, hour=hours.astype(str), mean_p2=value,
                             reading_count=22.0, is_valid=True))


class SensorCommunityTests(unittest.TestCase):
    def test_default_source_keeps_existing_eea_ids(self):
        r = rows()[0]
        eea = normalize(r, 1)
        self.assertEqual(eea['sensor_id'], 'EEA:SYNTHETIC/A')
        self.assertEqual(eea['id'], normalize(r, 1, source='EEA')['id'])
        sc = normalize(r, 1, source='SENSOR_COMMUNITY')
        self.assertEqual(sc['sensor_id'], 'SENSOR_COMMUNITY:SYNTHETIC/A')
        self.assertEqual(sc['source'], 'SENSOR_COMMUNITY')
        self.assertNotEqual(sc['id'], eea['id'])
        with self.assertRaises(ValueError): normalize(r, 1, source='OTHER')

    def test_conversion_is_utc_and_ingestable(self):
        out = to_eea_rows(hourly())
        self.assertEqual(str(out['Start'].dt.tz), 'UTC')
        records = [normalize(r, 1, source='SENSOR_COMMUNITY') for r in out.to_dict('records')]
        self.assertEqual(records[0]['sensor_id'], 'SENSOR_COMMUNITY:19119')
        self.assertEqual(records[0]['start'], '2026-11-01T00:00:00+00:00')
        self.assertEqual(len(episodes(records)), 1)

    def test_invalid_and_missing_hours_are_kept_as_invalid(self):
        h = hourly()
        h.loc[10, ['mean_p2', 'reading_count', 'is_valid']] = [None, 0, False]  # no readings
        h.loc[11, ['mean_p2', 'reading_count', 'is_valid']] = [40.0, 3, False]  # too few readings
        out = to_eea_rows(h)
        self.assertEqual(len(out), 30)
        self.assertEqual(list(out.loc[10:11, 'Validity']), [-1, -1])
        self.assertTrue(out.loc[10:11, 'Value'].isna().all())
        records = [normalize(r, 1, source='SENSOR_COMMUNITY') for r in out.to_dict('records')]
        self.assertFalse(records[11]['valid'])
        self.assertEqual(episodes(records), [])  # the gap breaks every 24 h window

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError): to_eea_rows(hourly().drop(columns='is_valid'))
        with self.assertRaises(ValueError): to_eea_rows(pd.concat([hourly(2), hourly(2)]))
        bad = hourly(); bad.loc[0, 'mean_p2'] = None
        with self.assertRaises(ValueError): to_eea_rows(bad)
        aware = hourly(); aware['hour'] = pd.date_range('2026-11-01', periods=30, freq='h', tz='UTC')
        with self.assertRaises(ValueError): to_eea_rows(aware)


if __name__ == '__main__': unittest.main()
