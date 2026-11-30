# Real geography preparation and remaining sensor inputs

The official Riga neighbourhood GeoPackage is now saved at
`data/raw/geography/apkaimes.gpkg`. Source, licence, retrieval date and SHA-256 are
recorded in `data/raw/geography/source.json`. Attribution: Rīgas valstspilsētas
pašvaldība, Rīgas apkaimes, CC-BY-4.0, https://data.gov.lv/dati/eng/dataset/rigas_apkaimes.
These are neighbourhoods, not administrative districts; the graph retains the project's
District label. This snapshot uses EPSG:10306 (LKS-2020 / Latvia TM), projected metres.
Do not relabel this file as EPSG:3059; its declared CRS is used directly.

## Reproduce the preparation

```sh
source .venv/bin/activate
pip install -r requirements-geography.txt
# The checked-in snapshot can be re-downloaded to a separate path for comparison:
curl -fL 'https://data.gov.lv/dati/dataset/ddc24ef1-4db4-46ce-a035-258b6ed69d91/resource/7c652b48-c5ca-44a9-8dd2-32e869253f29/download/apkaimes.gpkg' -o /tmp/apkaimes.gpkg
python -m src.graph.prepare_geography --boundaries data/raw/geography/apkaimes.gpkg
set -a
source .env
set +a
python -m src.graph geography --districts data/processed/geography/districts.csv --mappings data/processed/geography/mappings.csv --neighbours data/processed/geography/neighbours.csv
python -m src.graph episodes
```

Output: 58 districts, 109 adjacency pairs. Eight additional contacts are corner-only
and excluded. Adjacency is an exact positive-length shared polygon boundary, with
length in the source projected metres. No buffer, snapping or corner-link rule is
applied. IDs use `GEO_RIGA:` plus the slug from the source's official `apkaimes.lv`
link, not the file's unstable row number. Source names and links determine the IDs;
future authority URL changes require a reviewed alias migration rather than automatic
renumbering. Source geometry is validated, never silently repaired.

These real nodes/edges have been imported into the project database twice with
unchanged counts. The synthetic demo remains as a separate component. Rebuild restored
all 141 episodes (139 real and 2 synthetic) after geography invalidation.

## Complete sensor mapping

Current `mappings.csv` contains only its header: no real assignment is fabricated.
`unresolved.csv` records why each sensor remains unassigned:

- `LV/SPO-LV0RKR9_06001_100`: exact station association STA-LV0RKR9 is present,
  but metadata coordinates are missing.
- `LV/SPO-LV0RKR9_06001_101`: exact sampling-point-to-station association is absent.
  A similar ID suffix is not evidence of an association.

Request an official EEA/LVĢMC metadata export with SamplingPoint, AirQualityStation,
longitude, latitude, coordinate reference system, source/version and applicable dates.
The existing EEA coordinate-service script 04 is preserved. Both the primary station
endpoint and its official alternate timed out during this session. Historical national
station references are not substituted for verified sampling-point associations over
this dataset's time range.

Prepare two inputs from the verified export:

1. Metadata CSV using the existing column names `SamplingPoint,AirQualityStation`.
2. Station coordinates CSV `station_id,longitude,latitude,provenance`, where longitude
   and latitude are WGS84 degrees and provenance identifies the authority/export version.
   Coordinates must describe the station used by that exact sampling point. If a
   station moved, this prototype's static mapping cannot represent its history;
   split the temporal model or restrict the analysed period before assigning it.

Then run:

```sh
python -m src.graph.prepare_geography --boundaries data/raw/geography/apkaimes.gpkg --metadata /path/to/verified_metadata.csv --coordinates /path/to/verified_station_coordinates.csv
# Review mappings.csv, mapping_review.csv, and unresolved.csv before importing.
python -m src.graph geography --districts data/processed/geography/districts.csv --mappings data/processed/geography/mappings.csv --neighbours data/processed/geography/neighbours.csv
python -m src.graph episodes
```

The preparer joins exact sampling-point IDs to station IDs and projects WGS84 points
into the boundary file's declared CRS. A point must lie strictly inside exactly one
polygon. A point on a boundary, outside the city, or within the default 100 m review
margin is left unresolved. The margin is a prototype review heuristic, not a certified
coordinate accuracy. WGS84→LKS-2020 may use a ballpark datum transform with these
libraries; near-boundary cases require reviewed transformation accuracy and location
evidence. The margin alone does not certify the input coordinates. Coordinate source
quality and temporal validity still require verification by the data provider.

Current boundaries are a static 2026 snapshot, not historical district boundaries for
2013–2025. A mapping is a retrospective classification using that snapshot.

## View real neighbourhoods

```cypher
MATCH p=(a:District)-[:NEIGHBOUR_OF]->(b:District)
WHERE a.id STARTS WITH 'GEO_RIGA:'
RETURN p;
```

No LOCATED_IN links currently connect real sensors to these districts. Consequently,
real district-level episode results are not yet available. Also, the repository has
only one hourly PM2.5 sampling point. Even after locating it, observing real pollution
episodes simultaneously in neighbouring districts requires additional valid hourly
series from sensors in other districts. Daily data cannot supply the missing hourly
coverage. Keep synthetic overlap results explicitly labelled as demonstrations.

## Checks

`python -m unittest tests.test_geography -v`: four GIS tests pass, covering exact
associations, unknown points, missing coordinates, review margins, projected CRS,
nonfinite coordinates, border-versus-corner contact and stable IDs/order. All 11 offline
tests pass together; the separately opt-in Desktop lifecycle test passed earlier.
The GIS package is optional for ordinary graph ingestion/querying.

### Independent metadata investigation

We also investigated the public sources ourselves. A fresh legacy export still has
missing coordinates and no `_101` association. The API confirms both exact IDs but
provides only an inventory, while its verified Riga PM2.5 download query still returns
the two existing series. The official 2021 report provides historical LV0RKR9 coordinate
evidence and a Centrs candidate, retained for review rather than imported. See
[metadata research](metadata_research.md) for sources, snapshots, failures and the
remaining exact identity, coordinate-datum and location-history checks.

## Display provisional historical evidence in Neo4j

A review-only mapping is now available for the daily `_100` sampling point, whose
station association STA-LV0RKR9 is known exactly from metadata. The official 2021
station coordinates produce a Centrs candidate using the static 2026 polygons.
Coordinate-datum interpretation and full-period location validity remain unconfirmed.
The hourly `_101` point is not assigned, because its station association is unknown.

This evidence is stored using **CANDIDATE_LOCATED_IN**, with `status='provisional'`
and `eligible_for_analysis=false`. It does not create LOCATED_IN or IN_DISTRICT edges,
change observations, or affect episode calculations. Candidate longitude/latitude,
evidence year, source and limitations are properties of the review relationship,
not authoritative Sensor coordinates. Candidate evidence never becomes verified
merely by importing it. No location-validity interval is inferred from the report year.

```sh
set -a
source .env
set +a
python -m src.graph candidate-locations --file data/processed/geography/candidate_mappings.csv
python -m src.graph query cypher/location_review.cypher --params '{"sensor":"EEA:LV/SPO-LV0RKR9_06001_100"}'
```

In Desktop Query, run this to display the provisional link and neighbouring districts:

```cypher
MATCH p=(s:Sensor {id:'EEA:LV/SPO-LV0RKR9_06001_100'})
        -[:CANDIDATE_LOCATED_IN]->(d:District)
OPTIONAL MATCH neighbours=(d)-[:NEIGHBOUR_OF]-(n:District)
RETURN p, neighbours;
```

Click the CANDIDATE_LOCATED_IN relationship to inspect its limitations. The daily
sensor has no hourly-derived Episode nodes; the 139 real hourly episodes remain
sensor-level and unmapped. The synthetic district demo still works independently.

Candidate CSV contract: sensor_id,station_id,district_id,longitude,latitude,
evidence_year,boundary_distance_m,evidence_source,limitations. All fields are required;
coordinates/distances must be finite, and the stored Sensor.station_id must match
exactly. Input cannot set `eligible_for_analysis=true` or change the provisional
status. IDs hash normalized evidence; replay preserves graph counts and creation
time. Changes to evidence create a distinct review relationship, retaining provenance.
The importer accepts curated review evidence rather than performing its own GIS
calculation; the checked-in candidate derives from station_candidates.csv and the
reported spatial calculation. Neither candidate CSV belongs in the verified
`geography --mappings` flow. Use the dedicated command above.

The candidate input uses `evidence_source` instead of the verified contract's
`provenance` header, so passing it to `geography --mappings` fails validation
before any write. Candidate review cannot accidentally promote a location.
