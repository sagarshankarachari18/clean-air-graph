# Implementation verification — 2026-11-29

## Initial checks before Desktop connection

- `python3 -m unittest discover -v`: six pure-model tests passed; the opt-in
  database test was skipped. Tests cover replay/correction ordering, historical
  conflicts, offset-equivalent timestamps, naive-time rejection, invalid values,
  hourly/daily separation, missing/insufficient coverage, exact threshold equality,
  episode splitting/merging/removal, late restoration, half-open overlaps and
  reversed/self adjacency validation.
- `RUN_NEO4J_INTEGRATION=1 python3 -m unittest tests.test_neo4j_integration -v`:
  explicitly attempted; skipped because Docker executable is unavailable.
  **No real Neo4j integration assertions or Cypher executions have run here.**
  Compose startup/health check also remain unverified at runtime. The provided test
  creates only its own disposable container and exercises graph counts, two replays,
  corrections, stale/conflicting input, invalidations, late arrivals, episode rebuilds,
  geography replay, touching intervals and every supplied query.
- Both repository Parquet files passed normalization under an explicit UTC assumption:
  38,350 records, zero rejected structural rows, 38,350 distinct observation IDs.
  Daily: 3,286 records, 347 source-invalid. Hourly: 35,064 records, 583 source-invalid
  plus 127 negative source-valid readings. Total analytical exclusions: 1,057.
  The pure episode calculation yielded 139 hourly sensor episodes and zero daily
  episodes; these are validation diagnostics, not verified real-time geographic results.
- CLI `ingest --validate-only` confirmed 38,350 real rows and 96 synthetic rows,
  zero rejected; CLI help and synthetic Parquet generation succeeded.
- `python3 -m compileall -q src/graph tests` and `git diff --check` passed.

Initial sandboxed dependency download failed due to network restrictions. The Neo4j
5.28.8 driver was subsequently installed with authorized network access. Slow downloads
of newer PyArrow were cancelled; compatible cached versions are used for validation.
System pandas 2.3.3 / PyArrow 22.0.0 were used for initial offline checks.

Remaining external prerequisites: Docker; authoritative confirmation of Parquet source
timezone; official district boundaries, station coordinates and verified sampling-point
mappings/adjacency. The hourly `_101` sampling point lacks an exact metadata station
mapping, which is intentionally left empty.

Final isolated-environment verification also passed using `.venv/bin/python`:
six offline tests, 38,350 CLI-validated records, compileall, diff whitespace check,
and `.venv/bin/pip check` (no broken requirements). Installed graph dependencies:
Neo4j driver 5.28.8, pandas 2.3.3, PyArrow 22.0.0. The explicitly requested integration
run again skipped at the Docker availability check, before contacting any database.


## Desktop follow-up verification

Connected successfully to the user's dedicated, initially empty Clean Air Graph
instance: Neo4j 2026.10.2 Enterprise at localhost. The real integration test now has
an explicit Desktop backend which creates a uniquely named temporary database and
removes only that database afterward.

The first database run exposed a revision ID bug: assigning the full observation
property map to a revision overwrote its unique ID. Fixed by excluding the observation
`id` from revision properties, and added a database assertion that every revision ID
matches its `revision_id` property. No demo data was loaded before this fix.

The real integration lifecycle test then PASSED, including both replay count checks,
newer corrections, stale replays, same-revision conflicts, all six query files,
half-open touching intervals, late arrivals, invalidations, episode split/merge/removal,
raw rolling comparison, geography replay and daily/hourly separation. The temporary
database was cleaned up. Six offline tests also passed again after the fix.

This supersedes the initial statement that no real Neo4j queries had been executed.
Docker/Community-image runtime and Compose health checks remain unexecuted; Desktop
Enterprise results do not establish the pinned Community image's runtime behavior.

The main project database now contains the synthetic demo only: 2 Sensors,
96 Observations, 96 ObservationRevisions, 2 Districts, 2 Episodes, 1 Pipeline;
96 OBSERVED, 96 HAS_REVISION, 2 LOCATED_IN, 1 NEIGHBOUR_OF, 2 HAS_EPISODE and
2 IN_DISTRICT relationships. CLI import reported 96 imported; replay reported
96 unchanged. The overlap query returned 90,000 seconds, and the active-component
query returned one group containing synthetic:A and synthetic:B. System database
listing afterward showed only neo4j and system, confirming test-database cleanup.
The real Parquet files have not been loaded into this database while their source
timezone remains unconfirmed.


## Upstream and timezone follow-up

Fetched origin at the user's request. `origin/main` and the contribution branch's
base remain at `67b10f7` (Adding Riga PM2.5 data gap analysis); there were no newer
upstream commits to integrate. No push or remote modification was performed.

Timezone was resolved from the EEA download-service page, linked from its official
Datahub entry: hourly/variable Parquet Start/End use fixed UTC+01; daily values retain
the country-reported zone. The exact daily sampling point's checked-in metadata also
specifies UTC+01. Both repository files therefore use the explicit `Etc/GMT-1`
normalization configuration. Added a winter/summer regression test proving this
fixed-offset interpretation does not apply daylight-saving time. All seven offline
tests passed. The earlier UTC-based diagnostic was only validation, not an import.
Sources:
- https://eeadmz1-downloads-webapp.azurewebsites.net/
- https://www.eea.europa.eu/en/datahub/datahubitem-view/778ef9f5-6293-4846-badd-56a29c70880d
- data/processed/latvia_pm25_metadata.csv (SamplingPoint SPO-LV0RKR9_06001_100)

The real import completed successfully: 38,350 imported, zero conflicts/rejections.
An identical replay reported 38,350 unchanged and zero imports/updates. Counts before
and after replay were identical: 76,899 nodes, 76,895 relationships, 38,446 revisions
(including the demo). Rebuild produced 141 episodes: 139 for the real hourly sampling
point plus 2 synthetic-demo episodes. Daily observations produced no episodes.
Real analytical-valid counts: 34,354 hourly and 2,939 daily. Real sensors have no
LOCATED_IN links because verified geography is still absent; synthetic districts
remain attached only to synthetic sensors. Real data and the synthetic demo therefore
coexist without fabricated geographic links.

Independent database raw/materialized comparisons passed for two real-data windows:
- 2022-01-01T00:00Z to 2022-01-08T00:00Z: zero qualifying hours in both calculations.
- 2022-01-08T14:00Z to 2022-01-10T14:00Z: exactly 48 qualifying hourly intervals
  in both calculations, with raw rolling means from 15.381666666666668 to
  34.19416666666666 ug/m3. This positive window is inside the first real episode.

Final project counts after rebuild: 77,040 nodes, 77,038 relationships,
38,446 revision nodes. Pipeline.episodes_dirty=false. These counts include the
retained synthetic demo. Compilation and whitespace checks pass.

## Official geography follow-up

Downloaded the official CC-BY-4.0 Riga GeoPackage: 58 valid polygons, source CRS
EPSG:10306, SHA-256 c6db198afb6ae127b08b98d24995f06f6d27acb9bd7172a60f59d696d1b99ab5.
Computed 109 positive-length shared-border pairs, excluding 8 corner-only contacts.
Saved the raw snapshot/source manifest and reproducible CSVs with unresolved-input
reporting. Imported real districts/adjacency twice into Desktop; both passes left
58 real Districts and 109 real NEIGHBOUR_OF edges. Rebuilt all 141 episodes afterward.

Four new optional GIS tests passed; all 11 offline tests passed together. The GIS
suite was rerun after switching point transformation to scalar pyproj calls, and
passed without the earlier NumPy conversion deprecation warning. Compilation and
whitespace checks pass. No real LOCATED_IN links were created: station coordinates
are absent, the hourly sampling point lacks an exact metadata station association,
and both official EEA station-coordinate endpoints timed out. No historical station
coordinate or suffix-based inference was substituted. See geography_setup.md.

## Provisional location display follow-up

Added a dedicated candidate-locations importer and review query. The one checked-in
candidate links the known daily sampling point to Centrs using historical station
evidence; it is stored only as CANDIDATE_LOCATED_IN with status=provisional and
eligible_for_analysis=false. The hourly point is not assigned. Verified mapping CSVs
remain empty. The candidate CSV's distinct evidence_source contract prevents it from
being accidentally accepted by geography --mappings.

14 offline tests passed (including three candidate tests). The expanded real Desktop
integration test passed in a separate temporary database, verifying candidate replay
preserves counts and creation time, unknown station associations are rejected, and
candidate-only sensors do not give their hourly episodes IN_DISTRICT relationships
after rebuild. Compilation and whitespace checks passed.

Imported the single provisional daily link twice in the project database: exactly one
candidate relationship exists. The existing 139 real hourly episodes are unchanged;
no real LOCATED_IN relationship was added. The review query returns six neighbour
paths. Neo4j Desktop's Query view was run and visually verified: 8 nodes (1 Sensor,
7 Districts), 7 relationships (1 CANDIDATE_LOCATED_IN, 6 NEIGHBOUR_OF). The graph is
left open in an expanded result frame for review. This is a graph visualization of
provisional evidence, not confirmation of a real hourly district episode assignment.
