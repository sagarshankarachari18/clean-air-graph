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

    def test_reject_wrong_crs_and_bad_coordinates(self):
        with self.assertRaises(ValueError): prepare(self.boundaries().to_crs(4326),[],[],[],'SYNTHETIC')
        with self.assertRaises(ValueError):
            prepare(self.boundaries(),[],[],[dict(station_id='s',longitude=float('nan'),latitude=0,provenance='SYNTHETIC')],'SYNTHETIC')


if __name__=='__main__': unittest.main()
