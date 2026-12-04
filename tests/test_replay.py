"""Offline tests for the Role 3 replay and synthetic data. No database needed.

Run from the project root: python -m unittest tests.test_replay -v
"""
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from src.graph.model import episodes, normalize, revision_status
from src.replay import generate_fake_data as fake
from src.replay.replay import group_by_hour, load_records

ROOT = Path(__file__).resolve().parents[1]
REAL_HOURLY = ROOT / "data/raw/eea/riga_pm25/SPO-LV0RKR9_06001_101.parquet"
BOUNDARIES = ROOT / "data/raw/geography/apkaimes.gpkg"


def synthetic():
    rng = np.random.default_rng(fake.SEED)
    observations = fake.build_observations(rng)
    return observations, fake.build_corrections(observations, rng)


def episodes_per_sensor(rows):
    by_sensor = defaultdict(list)
    for row in rows:
        by_sensor[row["sensor_id"]].append(row)
    return {sensor: episodes(sensor_rows) for sensor, sensor_rows in by_sensor.items()}


class SyntheticDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.observations, cls.corrections = synthetic()
        cls.rows = [normalize(row, 1) for row in cls.observations.to_dict("records")]

    def test_same_seed_gives_same_data(self):
        observations, corrections = synthetic()
        pd.testing.assert_frame_equal(observations, self.observations)
        pd.testing.assert_frame_equal(corrections, self.corrections)

    @unittest.skipUnless(REAL_HOURLY.exists(), "real EEA file not available")
    def test_same_columns_as_real_eea_file(self):
        self.assertEqual(list(self.observations.columns), list(pd.read_parquet(REAL_HOURLY).columns))

    def test_every_row_is_accepted_by_the_graph_model(self):
        self.assertEqual(len(self.rows), len(self.observations))
        self.assertEqual(len({row["id"] for row in self.rows}), len(self.rows))
        invalid = [row for row in self.rows if not row["valid"]]
        self.assertTrue(invalid and all(row["invalid_reason"] == "source_invalid" for row in invalid))

    def test_expected_episodes(self):
        found = episodes_per_sensor(self.rows)
        counts = {sensor.split("/")[1]: len(found.get(sensor, [])) for sensor in map(fake.sensor_id, [s[0] for s in fake.SENSORS])}
        self.assertEqual(counts["agenskalns"], 0)  # clean control sensor
        self.assertEqual(counts["teika"], 3)  # the 3 hour gap splits one episode in two
        self.assertEqual(sum(counts.values()), 14)
        affected = {district for *_, districts in fake.EPISODES for district in districts}
        self.assertEqual({d for d, n in counts.items() if n}, affected)

    def test_corrections_update_values_but_not_episodes(self):
        current = {row["id"]: row for row in self.rows}
        updates = [normalize(row, 2) for row in self.corrections.to_dict("records")]
        self.assertEqual({revision_status(current[row["id"]], row) for row in updates}, {"updated"})
        self.assertTrue(all(row["value"] != current[row["id"]]["value"] for row in updates))

        corrected = dict(current, **{row["id"]: row for row in updates})
        self.assertEqual(episodes_per_sensor(corrected.values()), episodes_per_sensor(self.rows))

    @unittest.skipUnless(BOUNDARIES.exists(), "district boundaries not available")
    def test_sensors_lie_inside_their_district(self):
        try:
            import geopandas as gpd
        except ImportError:
            self.skipTest("geopandas not installed")
        boundaries = gpd.read_file(BOUNDARIES)
        boundaries["district_id"] = "GEO_RIGA:" + boundaries["saite"].str.rstrip("/").str.split("/").str[-1]
        sensors = fake.build_sensors()
        points = gpd.GeoDataFrame(sensors, geometry=gpd.points_from_xy(sensors.lon, sensors.lat), crs=4326)
        joined = gpd.sjoin(points.to_crs(boundaries.crs), boundaries[["district_id", "geometry"]], predicate="within")
        self.assertEqual(dict(zip(joined.sensor_id, joined.district_id_right)),
                         dict(zip(sensors.sensor_id, sensors.district_id)))


class LoadRecordsTests(unittest.TestCase):
    def write(self, frame):
        path = Path(self.tmp.name) / f"part{len(list(Path(self.tmp.name).iterdir()))}.parquet"
        frame.to_parquet(path, index=False)
        return path

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.observations, _ = synthetic()

    def test_records_are_sorted_by_event_time_across_files(self):
        shuffled = self.observations.sample(frac=1, random_state=1)
        files = [self.write(shuffled.iloc[:3000]), self.write(shuffled.iloc[3000:])]
        records, rejected = load_records(files, 1)
        self.assertEqual(rejected, [])
        self.assertEqual(len(records), len(self.observations))
        keys = [(pd.Timestamp(r["start"]), r["sensor_id"]) for r in records]
        self.assertEqual(keys, sorted(keys))

    def test_window_includes_start_and_excludes_end(self):
        records, _ = load_records([self.write(self.observations)], 1, start="2026-10-02", end="2026-10-03")
        times = {pd.Timestamp(r["start"]) for r in records}
        self.assertEqual(min(times), pd.Timestamp("2026-10-02", tz="UTC"))
        self.assertEqual(max(times), pd.Timestamp("2026-10-02 23:00", tz="UTC"))

    def test_live_mode_sends_one_data_hour_per_batch(self):
        records, _ = load_records([self.write(self.observations)], 1, end="2026-10-02")
        groups = group_by_hour(records)
        self.assertEqual(len(groups), 24)
        self.assertEqual(sum(len(g) for g in groups), len(records))
        self.assertTrue(all(len({r["start"] for r in g}) == 1 for g in groups))
        self.assertTrue(all(len(g) <= len(fake.SENSORS) for g in groups))

    def test_naive_eea_times_need_a_source_timezone(self):
        naive = self.observations.head(3).copy()
        for column in ("Start", "End"):
            naive[column] = naive[column].dt.tz_localize(None)
        path = self.write(naive)

        records, rejected = load_records([path], 1)
        self.assertEqual((len(records), len(rejected)), (0, 3))

        records, rejected = load_records([path], 1, source_timezone="Etc/GMT-1")  # EEA: UTC+1
        self.assertEqual(rejected, [])
        self.assertEqual(pd.Timestamp(records[0]["start"]), pd.Timestamp("2026-09-30 23:00", tz="UTC"))


if __name__ == "__main__":
    unittest.main()
