# Independent investigation of missing sensor metadata

Research date: 2026-11-29. The implementation team can perform collection and GIS work
without delegating it to a teammate. Verified geography still requires authoritative
sampling-point identity and location evidence; source access and coverage cannot be
replaced by guessing from similar identifiers.

## Findings

The official EEA download API was queried directly with countries=[LV], cities=[Riga],
pollutants=[PM2.5], dataset=2. `/City/GetCountryCitySpos` confirms that the exact daily
and hourly points exist (internal PKs 27413 and 74483). It does not identify their
physical stations or coordinates. `/List` and the city inventory include records for
other pollutants despite that request filter; those inventory counts are not evidence
of available PM2.5 time series.

`/ParquetFile/urls` returns exactly the two existing PM2.5 series: `_100` and `_101`.
This query did not discover another verified historical Riga hourly series. It does
not establish that no other provider, unverified dataset or station exists.

A fresh download of the exact legacy metadata file used by script 01 still contains
only the known PM2.5 `_100` station association, with missing coordinates; `_101` is
absent. The full response had 44,523 rows. The saved TSV is a filtered subset, with
the full-response hash and query provenance recorded in
`data/raw/geography/eea_metadata_research.json`. Official API response snapshots are
stored alongside it. No original teammate input was overwritten.

The EEA public Discodata SQL service and metadata viewer returned HTTP 403 from the
application gateway in this environment. The station-coordinate services had already
timed out. No credentials, TLS verification changes or access-control workaround were
used to obtain data.

## Historical location evidence

The official LVGMC report for 2021, published in 2022, table 1.2 on printed page 4,
identifies LV0RKR9 at latitude 56°57′17″ and longitude 24°06′17″. The table was visually
checked against the original PDF. Source:
https://videscentrs.lvgmc.lv/files/Gaiss/Gaisa_kvalitate/Novertejums%20par%20sals_smilts%20un%20dabisko%20avotu%20radito%20ietekmi%20uz%20dalinu%20PM10%20konc%20Riga_2021.pdf

A review-only candidate is in `data/processed/geography/station_candidates.csv`.
Interpreting those coordinates as WGS84 and transforming to the official boundary
CRS places the point inside Centrs, approximately 179.843 m from its boundary.
The table does not explicitly establish its coordinate datum, a location timeline
covering the complete measurement period, or the hourly `_101` station association.
Therefore this candidate is **not approved for import**. No EEA sensor is in the mapping
file and EEA sensors have no LOCATED_IN links (only Sensor.Community sensors do). The PDF's source/hash,
page and limitations are saved in `lvgmc_2021_coordinate_evidence.json`; the full PDF
is not republished in the repository.

## What still resolves the gap

Obtain an official metadata export with the exact `_101` sampling-point association,
coordinates/CRS and applicable dates. This can be done by us through a working public
metadata export or by requesting those fields from EEA/LVGMC; it need not be another
team member's implementation task. No message to the providers has been sent.

After verification, follow `docs/geography_setup.md`: build the exact-association and
station-coordinate inputs, run `src.graph.prepare_geography`, review unresolved rows,
import geography, then rebuild episodes. If movement is documented, model temporal
locations or restrict the analytical period before using the static LOCATED_IN model.

Additional hourly data from other districts is a separate coverage requirement for
real adjacent-district episode overlaps. The existing synthetic overlap demo remains
valid for testing but is not evidence of real simultaneous pollution across Riga.

## Alternative official sources checked

The email request remains an unsent draft. Additional public-source checks found:

| Source | Available evidence | Suitability |
|---|---|---|
| Riga municipal monitoring information, https://mvd.riga.lv/par-mums/darbibas-jomas/vides-parvalde/gaisa-kvalitate/gaisa-monitorings-riga/ | Named stations, addresses, and the Pārdaugava PM2.5 station | Supports collecting a separate municipal dataset; does not establish an EEA sampling-point crosswalk |
| Municipal live portal, https://gmsd.riga.lv/main.php | Current station readings and a 2026 workbook download | Provisional data; inspect aggregation and time conventions before ingestion |
| Municipal historical portal, https://gmsd.riga.lv/legacy2024/main.php | Annual Excel downloads for 2019–2025 | Historical PM2.5 charts explicitly use 24-hour rolling means; do not treat these as raw hourly observations or apply another 24-hour roll |
| Latvia open-data INSPIRE WFS catalogue, https://data.gov.lv/dati/dataset/valsts-atmosfras-gaisa-kvalittes-novrojumu-stacijas-inspire | Working LVGMC WFS endpoint with declared ETRS89 EPSG:4258 | Actual facility response contains weather/water records, not the target pollution station; catalogue title alone is insufficient |
| EEA public ArcGIS item c946494c142040208e3a5b32716bab64, https://eea.maps.arcgis.com/home/item.html?id=c946494c142040208e3a5b32716bab64 | Official map configuration, available through ArcGIS Online | References the same unavailable air.discomap station backend rather than an independent metadata copy |

The 2024 municipal workbook at
https://gmsd.riga.lv/legacy2024/downloads/RGKI_2024.xlsx was downloaded read-only and
its three worksheet headers inspected. It labels PM2.5 units but does not establish
raw-hourly status, a source timezone or source validity flags. The parent portal's
rolling-average label must not be discarded. Missing data appear as N.D.; zero must
not automatically mean missing. The workbook was neither modified nor imported.

The working Latvian WFS request was:
`https://geo-dpps.viss.gov.lv/api/DPPSPackage/client/Valsts_atm_313_OBchEt/e40927e7-bc24-4847-9bfc-03e3865a3166?service=WFS&version=2.0.0&request=GetFeature&typeNames=ef%3AEF.EnvironmentalMonitoringFacilities&outputFormat=application%2Fjson&count=10000`.
It returned 895 facilities: 483 surface-water, 385 hydrogeology and 27 meteorology.
No feature contained Kronvalda, LV0RKR9, LV0026A or the exact hourly sampling-point
ID. These observations describe this response, not a claim that the national station
dataset does not exist. Weather-station coordinates were not substituted for an
air-pollution station. The source is reachable, but this dataset instance does not
resolve the missing identity link.

These sources offer useful supplementation and further collection routes. They do
not currently justify assigning the existing hourly EEA sensor to a real district.

### Subsequent review-only graph display

At the user's request, the known daily station's Centrs candidate is now visible in
Neo4j through CANDIDATE_LOCATED_IN, explicitly provisional and analytically ineligible.
This does not promote the candidate to a verified LOCATED_IN mapping. The hourly
sampling point remains unassigned. See geography_setup.md for the dedicated import
command, distinct candidate CSV contract, graph query and source limitations.
