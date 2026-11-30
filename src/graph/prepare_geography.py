"""Prepare graph CSVs from official Riga polygons and optional verified station coordinates.

python -m src.graph.prepare_geography --boundaries data/raw/geography/apkaimes.gpkg
Coordinates contract: station_id,longitude,latitude,provenance (WGS84 degrees).
Sampling-point associations must match the metadata exactly; suffixes are never inferred.

Sensor.Community sensors are located directly from their own coordinates
(--sensor-community-coordinates, data/processed/sensor_coordinates.csv). Owners can hide
the exact position; the API then rounds it to 3 decimals, up to APPROXIMATE_ERROR_M away,
so those sensors need that much more distance from a boundary before they are assigned.

A sensor inside the review margin is assigned only through --reviewed
(data/processed/geography/reviewed_locations.csv): a person checked its position on a map.
A review can only confirm the district the geometry computes, never move a sensor.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlparse

# Worst case of rounding WGS84 to 3 decimals at Riga's latitude (57 N):
# hypot(0.0005 deg * 111.3 km, 0.0005 deg * 111.3 km * cos 57) = 64 m, rounded up.
APPROXIMATE_ERROR_M = 65


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def district_id(link):
    uri = urlparse(link)
    slug = uri.path.strip('/')
    if uri.hostname != 'apkaimes.lv' or not slug or '/' in slug:
        raise ValueError('district requires an official apkaimes.lv neighbourhood link')
    return 'GEO_RIGA:' + slug


def check_coordinate(c):
    lon, lat = float(c['longitude']), float(c['latitude'])
    if not math.isfinite(lon) or not math.isfinite(lat) or not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError('invalid WGS84 coordinate')


REVIEW_FIELDS = ['sensor_id', 'district_id', 'reviewed_by', 'review_date', 'evidence']


def prepare(boundaries, points, metadata, coordinates, provenance, review_margin_m=100, community=(), reviewed=()):
    from pyproj import Transformer
    from shapely.geometry import Point
    if not boundaries.crs or not boundaries.crs.is_projected:
        raise ValueError('boundaries must declare a projected CRS in metres')
    if any(axis.unit_name != 'metre' for axis in boundaries.crs.axis_info):
        raise ValueError('projected CRS must use metres')
    if not math.isfinite(review_margin_m) or review_margin_m < 0:
        raise ValueError('invalid boundary review margin')
    records = []
    for _, row in boundaries.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty or not geom.is_valid or geom.geom_type not in ('Polygon','MultiPolygon'):
            raise ValueError('invalid or non-polygon boundary')
        records.append(dict(id=district_id(row['saite']),name=row['apkaime'],geometry=geom))
    records.sort(key=lambda row: row['id'])
    if len({r['id'] for r in records}) != len(records):
        raise ValueError('duplicate official district link')
    districts = [dict(id=r['id'],name=r['name'],provenance=provenance) for r in records]
    edges, corners = [], 0
    for i, a in enumerate(records):
        for b in records[i+1:]:
            length = a['geometry'].boundary.intersection(b['geometry'].boundary).length
            if length > 0:
                edges.append(dict(district_a=a['id'],district_b=b['id'],shared_border_m=length))
            elif a['geometry'].touches(b['geometry']):
                corners += 1
    station_by_point = {}
    for m in metadata:
        point = 'LV/' + m['SamplingPoint'].removeprefix('LV/')
        station = m['AirQualityStation']
        if point in station_by_point and station_by_point[point] != station:
            raise ValueError('ambiguous metadata station association')
        station_by_point[point] = station
    station_coords = {}
    for c in coordinates:
        station = c['station_id']
        if not station or station in station_coords or not c['provenance'].strip():
            raise ValueError('duplicate station or missing coordinate provenance')
        check_coordinate(c)
        station_coords[station] = c
    reviews = {}
    for r in reviewed:
        if any(not str(r.get(f, '')).strip() for f in REVIEW_FIELDS) or r['sensor_id'] in reviews:
            raise ValueError('manual review needs ' + ', '.join(REVIEW_FIELDS) + ', once per sensor')
        reviews[r['sensor_id']] = r
    used_reviews = set()
    mappings, unresolved, review = [], [], []

    def within_margin(sensor, district, reason):
        """Inside the margin: a matching manual review assigns it, otherwise it stays unresolved."""
        r = reviews.get(sensor)
        if not r:
            unresolved.append(dict(sensor_id=sensor, reason=reason))
            return None
        if r['district_id'] != district['id']:
            raise ValueError(f'review of {sensor} says {r["district_id"]}, geometry says {district["id"]}')
        used_reviews.add(sensor)
        return f'; manually reviewed by {r["reviewed_by"]} on {r["review_date"]}: {r["evidence"]}'
    transform = Transformer.from_crs("EPSG:4326", boundaries.crs, always_xy=True)

    def locate(c):
        """(district, metres to its boundary), or (None, None) unless strictly inside one polygon."""
        position = Point(*transform.transform(float(c['longitude']), float(c['latitude']), errcheck=True))
        matches = [r for r in records if r['geometry'].contains(position)]
        if len(matches) != 1:
            return None, None
        return matches[0], matches[0]['geometry'].boundary.distance(position)
    for point in sorted(set(points)):
        sensor = 'EEA:' + point
        station = station_by_point.get(point)
        c = station_coords.get(station)
        if not station or not c:
            unresolved.append(dict(sensor_id=sensor,reason='no exact metadata station association' if not station else 'no verified coordinates for '+station))
            continue
        district, distance = locate(c)
        if not district:
            unresolved.append(dict(sensor_id=sensor,reason='outside polygons or on/inside ambiguous boundary'))
            continue
        review.append(dict(sensor_id=sensor,station_id=station,district_id=district['id'],boundary_distance_m=distance))
        note = ''
        if distance <= review_margin_m:
            note = within_margin(sensor, district, 'within boundary review margin; manual verification required')
            if note is None:
                continue
        mappings.append(dict(sensor_id=sensor,district_id=district['id'],provenance=f'{provenance}; exact metadata station={station}; coordinates={c["provenance"]}; boundary_distance_m={distance:.3f}{note}'))
    seen = set()
    for c in sorted(community, key=lambda c: int(c['sensor_id'])):
        sensor = 'SENSOR_COMMUNITY:' + str(int(c['sensor_id']))
        exact = str(c['exact_location']).strip()
        if sensor in seen or exact not in ('0', '1') or not c['provenance'].strip():
            raise ValueError('duplicate Sensor.Community sensor, unknown exact_location or missing provenance')
        seen.add(sensor)
        check_coordinate(c)
        margin = review_margin_m + (0 if exact == '1' else APPROXIMATE_ERROR_M)
        location = 'SC_LOCATION:' + str(c['location_id'])
        district, distance = locate(c)
        if not district:
            unresolved.append(dict(sensor_id=sensor,reason='outside the Riga neighbourhood polygons'))
            continue
        review.append(dict(sensor_id=sensor,station_id=location,district_id=district['id'],boundary_distance_m=distance))
        note = ''
        if distance <= margin:
            note = within_margin(sensor, district, f'within {margin:g} m boundary review margin'
                                 f'{"" if exact == "1" else " (approximate location)"}; manual verification required')
            if note is None:
                continue
        accuracy = 'exact' if exact == '1' else f'approximate, up to {APPROXIMATE_ERROR_M} m'
        mappings.append(dict(sensor_id=sensor,district_id=district['id'],provenance=f'{provenance}; Sensor.Community {location}; location {accuracy}; coordinates={c["provenance"]}; boundary_distance_m={distance:.3f}{note}'))
    unused = set(reviews) - used_reviews
    if unused:
        raise ValueError('manual review for a sensor that needs none or was not found: ' + ', '.join(sorted(unused)))
    return districts, edges, mappings, unresolved, review, corners


def write_csv(path, rows, fields):
    with open(path,'w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=fields,lineterminator="\n");writer.writeheader();writer.writerows(rows)


def main():
    import geopandas as gpd
    import pandas as pd
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--boundaries',required=True)
    parser.add_argument('--metadata',default='data/processed/latvia_pm25_metadata.csv')
    parser.add_argument('--coordinates')
    parser.add_argument('--observations',nargs='+')
    parser.add_argument('--output',default='data/processed/geography')
    parser.add_argument('--review-margin-m',type=float,default=100)
    parser.add_argument('--reviewed',help='reviewed_locations.csv: manual confirmations for sensors inside the review margin')
    parser.add_argument('--sensor-community-coordinates',help='sensor_coordinates.csv: Sensor.Community sensors located by their own coordinates')
    args=parser.parse_args()
    source=Path(args.boundaries)
    sha=hashlib.sha256(source.read_bytes()).hexdigest()
    provenance=f'Rigas valstspilsetas pasvaldiba; CC-BY-4.0; https://data.gov.lv/dati/eng/dataset/rigas_apkaimes; boundary_sha256={sha}'
    frames=gpd.read_file(source)
    paths=args.observations or sorted(Path('data/raw/eea/riga_pm25').glob('*.parquet'))
    points=set()
    for path in paths:
        points.update(pd.read_parquet(path,columns=['Samplingpoint'])['Samplingpoint'].unique())
    community=read_csv(args.sensor_community_coordinates) if args.sensor_community_coordinates else []
    result=prepare(frames,points,read_csv(args.metadata),read_csv(args.coordinates) if args.coordinates else [],provenance,args.review_margin_m,community,read_csv(args.reviewed) if args.reviewed else [])
    districts,edges,mappings,unresolved,review,corners=result
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    for name,rows,fields in [
        ('districts',districts,['id','name','provenance']),
        ('neighbours',edges,['district_a','district_b','shared_border_m']),
        ('mappings',mappings,['sensor_id','district_id','provenance']),
        ('unresolved',unresolved,['sensor_id','reason']),
        ('mapping_review',review,['sensor_id','station_id','district_id','boundary_distance_m'])]:
        write_csv(out/(name+'.csv'),rows,fields)
    summary=dict(crs=str(frames.crs),boundary_sha256=sha,districts=len(districts),neighbour_pairs=len(edges),corner_contacts_excluded=corners,verified_mappings=len(mappings),unresolved_sensors=len(unresolved),review_margin_m=args.review_margin_m)
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
