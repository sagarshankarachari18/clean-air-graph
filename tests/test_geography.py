"""Optional GIS tests: install requirements-geography.txt to run."""
import importlib.util
import math
import unittest

from src.graph.prepare_geography import prepare, district_id


@unittest.skipUnless(importlib.util.find_spec('geopandas'), 'optional geopandas dependency')
class GeographyTests(unittest.TestCase):
    def boundaries(self):
        import geopandas as gpd
        from shapely.geometry import box
        return gpd.GeoDataFrame(dict(apkaime=['A','B','C'],saite=[
            'https://apkaimes.lv/a/','https://apkaimes.lv/b/','https://apkaimes.lv/c/']),
            geometry=[box(-1000,-1000,1000,1000),box(1000,-1000,3000,1000),
                      box(1000,1000,3000,3000)],crs='EPSG:3857')

    def test_shared_border_not_corner_and_stable_ids(self):
        args=([],[],[],'SYNTHETIC')
        result=prepare(self.boundaries(),*args)
        self.assertEqual(len(result[1]),2)
        self.assertEqual(result[5],1)
        self.assertEqual(result[1],prepare(self.boundaries().iloc[::-1],*args)[1])
        self.assertTrue(all(e['shared_border_m']==2000 for e in result[1]))
        self.assertEqual(district_id('https://apkaimes.lv/a/'),'GEO_RIGA:a')
        with self.assertRaises(ValueError): district_id('https://example.com/a/')

    def test_only_exact_sampling_point_associations(self):
        meta=[dict(SamplingPoint='known',AirQualityStation='station')]
        coords=[dict(station_id='station',longitude='0',latitude='0',provenance='SYNTHETIC')]
        result=prepare(self.boundaries(),['LV/known','LV/unknown'],meta,coords,'SYNTHETIC')
        self.assertEqual(result[2][0]['district_id'],'GEO_RIGA:a')
        self.assertEqual(result[2][0]['sensor_id'],'EEA:LV/known')
        self.assertEqual(len(result[3]),1)
        self.assertIn('no exact metadata',result[3][0]['reason'])

    def test_missing_coordinates_and_boundary_review(self):
        meta=[dict(SamplingPoint='known',AirQualityStation='station')]
        result=prepare(self.boundaries(),['LV/known'],meta,[],'SYNTHETIC')
        self.assertEqual(result[2],[])
        self.assertIn('no verified coordinates',result[3][0]['reason'])
        coords=[dict(station_id='station',longitude=math.degrees(950/6378137),latitude=0,provenance='SYNTHETIC')]
        result=prepare(self.boundaries(),['LV/known'],meta,coords,'SYNTHETIC')
        self.assertEqual(result[2],[])
        self.assertIn('boundary review',result[3][0]['reason'])

    def test_sensor_community_exact_approximate_and_outside(self):
        def sensor(sid, metres, exact):
            return dict(sensor_id=str(sid), longitude=math.degrees(metres/6378137), latitude=0,
                        exact_location=str(exact), location_id='L'+str(sid), provenance='SYNTHETIC')
        community = [sensor(1, 880, 1),    # 120 m from the A/B border: exact, assigned
                     sensor(2, 880, 0),    # same place, approximate: needs 165 m
                     sensor(3, 700, 0),    # 300 m from the border: approximate, assigned
                     sensor(4, -1500, 1)]  # outside every polygon
        result = prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=community)
        self.assertEqual([m['sensor_id'] for m in result[2]],
                         ['SENSOR_COMMUNITY:1', 'SENSOR_COMMUNITY:3'])
        self.assertIn('location approximate', result[2][1]['provenance'])
        reasons = {u['sensor_id']: u['reason'] for u in result[3]}
        self.assertIn('approximate location', reasons['SENSOR_COMMUNITY:2'])
        self.assertIn('outside', reasons['SENSOR_COMMUNITY:4'])
        with self.assertRaises(ValueError):
            prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=[sensor(1, 0, 1), sensor(1, 0, 1)])
        with self.assertRaises(ValueError):
            prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=[sensor(1, 0, 'unknown')])

    def test_manual_review_confirms_but_never_moves(self):
        near = dict(sensor_id='5', longitude=math.degrees(950/6378137), latitude=0,
                    exact_location='1', location_id='L5', provenance='SYNTHETIC')
        def review(district):
            return dict(sensor_id='SENSOR_COMMUNITY:5', district_id=district, reviewed_by='tester',
                        review_date='2026-11-30', evidence='map check')
        result = prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=[near],
                         reviewed=[review('GEO_RIGA:a')])
        self.assertEqual(result[2][0]['district_id'], 'GEO_RIGA:a')
        self.assertIn('manually reviewed by tester', result[2][0]['provenance'])
        with self.assertRaises(ValueError):  # a review cannot move a sensor to another district
            prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=[near], reviewed=[review('GEO_RIGA:b')])
        far = dict(near, longitude=math.degrees(-500/6378137))
        with self.assertRaises(ValueError):  # a review for a sensor that needs none is stale
            prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=[far], reviewed=[review('GEO_RIGA:a')])
        with self.assertRaises(ValueError):  # evidence is required
            prepare(self.boundaries(), [], [], [], 'SYNTHETIC', community=[near],
                    reviewed=[dict(review('GEO_RIGA:a'), evidence='')])

    def test_reject_wrong_crs_and_bad_coordinates(self):
        with self.assertRaises(ValueError): prepare(self.boundaries().to_crs(4326),[],[],[],'SYNTHETIC')
        with self.assertRaises(ValueError):
            prepare(self.boundaries(),[],[],[dict(station_id='s',longitude=float('nan'),latitude=0,provenance='SYNTHETIC')],'SYNTHETIC')


if __name__=='__main__': unittest.main()
