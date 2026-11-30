import unittest
from datetime import timedelta
from decimal import Decimal

from src.graph.model import normalize, episodes, revision_status, neighbour_pairs, overlap
from tests.make_demo import rows


class ModelTests(unittest.TestCase):
    def normalized(self, n=48, value=20):
        return [normalize(r, 1) for r in rows(hours=n, value=value)]

    def test_identity_offsets_and_numeric_format(self):
        r = rows()[0]
        a = normalize(r, 1)
        r.update(Start='2025-01-01T02:00:00+02:00', End='2025-01-01T03:00:00+02:00', Value=Decimal('20.00'))
        b = normalize(r, 1, filename='different')
        self.assertEqual(a['id'], b['id'])
        self.assertEqual(a['fingerprint'], b['fingerprint'])
        r.update(Start='2025-01-01', End='2025-01-01T01:00')
        with self.assertRaises(ValueError): normalize(r, 1)
        self.assertEqual(normalize(r, 1, 'UTC')['id'], a['id'])

    def test_documented_eea_fixed_timezone(self):
        # The download service uses fixed UTC+01 for hourly Parquet, without DST.
        for date, expected in [('2025-01-02', '2025-01-01T23:00:00+00:00'),
                               ('2025-07-02', '2025-07-01T23:00:00+00:00')]:
            import pandas as pd
            r = dict(rows()[0], Start=date, End=pd.Timestamp(date)+pd.Timedelta(hours=1))
            self.assertEqual(normalize(r, 1, 'Etc/GMT-1')['start'], expected)

    def test_revisions(self):
        a = normalize(rows()[0], 1)
        b = normalize(dict(rows()[0], Value=30), 2)
        self.assertEqual(revision_status(None,a),'imported')
        self.assertEqual(revision_status(a,a,a['fingerprint']),'unchanged')
        self.assertEqual(revision_status(a,b),'updated')
        self.assertEqual(revision_status(b,a,a['fingerprint']),'stale')
        self.assertEqual(revision_status(a,dict(b,revision=1),a['fingerprint']),'conflicting')
        self.assertEqual(revision_status(b,a,'different'),'conflicting')

    def test_quality_and_period(self):
        for v in [None, float('nan'), float('inf'), -1, -999, 999]:
            self.assertFalse(normalize(dict(rows()[0], Value=v),1)['valid'])
        self.assertFalse(normalize(dict(rows()[0], Validity=-1),1)['valid'])
        with self.assertRaises(ValueError): normalize(dict(rows()[0], Unit='mg/m3'),1)
        with self.assertRaises(ValueError): normalize(dict(rows()[0], AggType='day'),1)
        daily = normalize(dict(rows()[0], AggType='day',End='2025-01-02T00:00Z'),1)
        self.assertNotEqual(daily['id'], self.normalized()[0]['id'])
        self.assertEqual(episodes([daily]),[])

    def test_coverage_threshold_and_late_arrival(self):
        self.assertEqual(episodes(self.normalized(23)),[])
        self.assertEqual(episodes(self.normalized(value=15)),[])
        r = self.normalized()
        e = episodes(r)
        self.assertEqual(len(e),1)
        self.assertEqual((e[0]['end']-e[0]['start']).total_seconds(),25*3600)
        self.assertEqual(episodes(r[:20]+r[21:])[0]['start'].hour,20)
        self.assertEqual(episodes(r),e)  # filling late hour restores full episode

    def test_exact_threshold_mean_is_not_an_episode(self):
        # 12x29.9 then 12x0.1 averages exactly 15, but naive float summation gives 15.000000000000009.
        # A plain loop, because sum() uses compensated summation on Python 3.12+.
        r = self.normalized(24)
        for i, row in enumerate(r):
            row['value'] = 29.9 if i < 12 else 0.1
        total = 0.0
        for x in r:
            total += x['value']
        self.assertGreater(total / 24, 15)
        self.assertEqual(episodes(r), [])

    def test_split_merge_remove(self):
        r = self.normalized(80)
        original = episodes(r)
        r[35]['valid'] = False
        self.assertEqual(len(episodes(r)),2)
        r[35]['valid'] = True
        self.assertEqual(episodes(r),original)
        for row in r: row['value']=15
        self.assertEqual(episodes(r),[])
        for row in r: row['valid']=False
        self.assertEqual(episodes(r),[])

    def test_overlaps_and_neighbours(self):
        a = episodes(self.normalized())[0]
        b = dict(start=a['end'],end=a['end']+timedelta(hours=1))
        self.assertIsNone(overlap(a,b))
        b['start']-=timedelta(hours=1)
        self.assertEqual(overlap(a,b)[2],3600)
        self.assertEqual(neighbour_pairs([dict(district_a='b',district_b='a')])[0]['a'],'a')
        for pairs in [[('a','a')],[('a','b'),('b','a')]]:
            with self.assertRaises(ValueError):
                neighbour_pairs([dict(district_a=a,district_b=b) for a,b in pairs])


if __name__ == '__main__': unittest.main()
