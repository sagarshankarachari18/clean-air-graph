# Graph database contribution

This adds Neo4j storage, revision-aware ingestion, reproducible pollution episodes and
Cypher analysis after scripts 01–10. Those scripts and their outputs are unchanged.
Run all commands from the repository root, with Python 3.10 or newer.

## Setup

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-graph.txt
cp .env.example .env
# Edit .env and replace the example password, then export it:
set -a
source .env
set +a
docker compose up -d --wait
python -m src.graph schema
```

The separate requirements file avoids changing the existing UTF-16 full-environment
export. Compose pins Community 5.26.34, without plugins. Neo4j 5.26 is the
[LTS series supported until November 2028](https://neo4j.com/docs/upgrade-migration-guide/current/).
Browser: http://localhost:7474; Bolt: bolt://127.0.0.1:7687. User: neo4j.
Both ports bind only to localhost. Password changes in `.env` do not reset an already
initialized volume's password; change it in Neo4j as well. `docker compose stop`
pauses the service; `docker compose down` removes the container but preserves the named
volume. Restart with `docker compose up -d --wait`. Do not use `down -v` on a database
you want to keep. Never commit `.env`.

## Using your existing Neo4j Desktop instance

Docker is optional for local development. Start the dedicated Clean Air Graph
instance in Desktop, copy `.env.example` to `.env` if needed, then set the local
URI (for this setup, `neo4j://127.0.0.1:7687`) and your instance password. Do not
commit or share the password. Export `.env` using the setup commands above, then
run `python -m src.graph schema` and the synthetic demo commands below.

Desktop Enterprise can run the integration suite without Docker by creating a fresh
randomly named `cleanairtest...` database. The test never clears your project database;
it drops only the temporary database it created. This requires database-management
privileges, available on the tested Desktop instance.

```sh
set -a
source .env
set +a
RUN_NEO4J_DESKTOP_INTEGRATION=1 python -m unittest tests.test_neo4j_integration -v
```

The current Desktop demo was verified on Neo4j 2026.10.2 Enterprise. The deployment
configuration still targets Community 5.26.34; Docker-specific compatibility and the
Compose health check must be verified separately when Docker is available.

## Model, identity and revisions

A Sensor represents one EEA sampling point, not an entire physical station.
`Sensor.id = EEA:<Samplingpoint>`, retaining the country prefix. Metadata's
`SamplingPoint` is matched to measurements' `Samplingpoint` by adding `LV/` where
necessary. `station_id` is a distinct metadata identifier, never inferred from a
filename or by trimming a sampling-point suffix. In the checked-in metadata the
hourly `_101` sampling point has no exact match, so its station ID remains empty.

Relationships:

- Sensor → OBSERVED → Observation → HAS_REVISION → ObservationRevision
- Sensor → LOCATED_IN → District
- District → NEIGHBOUR_OF → District (stored once, lexicographically ordered IDs)
- Sensor → HAS_EPISODE → Episode → IN_DISTRICT → District

Observation IDs hash source, sampling point, pollutant, aggregation type and UTC
interval start. End must agree with the aggregation duration. Values, filenames and
load times are excluded from identity. Unique constraints protect all node IDs.
Observation stores the latest accepted payload. ObservationRevision stores immutable
accepted revision payloads, source identifiers, raw value, file provenance and first
ingestion time. This includes invalidated observations, and previously unseen stale
revisions. Identical replay adds nothing. Filenames identify first arrival of a
revision; replaying a renamed copy does not change history.

`ResultTime` and `FkObservationLog` exist but repeat across annual batches, so neither
is an authoritative individual observation ID. ResultTime is retained as source text,
not used as a trusted per-observation revision clock. Explicit `--revision N` is a
nonnegative, monotonically ordered snapshot number assigned by the team. Maintain the
same revision for replay; increase it for a newer snapshot/correction. Do not assign a
higher number to an older download. Ordering is per logical observation, and batches
may contain partial snapshots; missing rows do not mean deletion. A same-ID/revision
payload mismatch is conflicting (even for a historical revision); an older revision
cannot replace the current one. Invalidations must be explicit source records.

The CLI reports imported, unchanged, updated, stale, conflicting and rejected counts;
rejected examples include filenames and zero-based row numbers. Conflicting rows are
left untouched. Rejections/conflicts produce exit code 2 while other valid rows still
commit. A failed batch rolls back; earlier batches persist, making replay safe.

Writes take a shared Pipeline node lock; use this CLI for all writes. No concurrent
schema changes or external graph mutations are supported. Batches default to 500;
the prototype issues parameterized statements per record inside each transaction.
This favors clarity over bulk-loader throughput. Revisions grow indefinitely.

Indexes on Observation.start support raw time-window selection, and Episode.start/end
support temporal episode scans. Sensor/district unique indexes support lookup; inspect
`EXPLAIN`/`PROFILE` before adding workload-specific indexes.

## Real data and time policy

The current files contain 35,064 hourly and 3,286 daily measurements. Start and End
are naive. The [EEA download service](https://eeadmz1-downloads-webapp.azurewebsites.net/),
linked from the [official EEA datahub](https://www.eea.europa.eu/en/datahub/datahubitem-view/778ef9f5-6293-4846-badd-56a29c70880d),
specifies fixed UTC+01 for hourly/variable Parquet starts and ends. Daily values retain
the country-reported timezone; this repository's exact daily `_100` SamplingPoint
metadata declares UTC+01. Thus both checked-in files are explicitly ingested with
`Etc/GMT-1` (IANA's sign is reversed), then normalized to UTC. This is a fixed offset,
not Riga civil time and not a daylight-saving zone. For other daily datasets, inspect
the exact sampling point's metadata instead of assuming this policy applies.

There remains no implicit timezone default. Naive input needs an explicit timezone;
aware timestamps retain their meaning and normalize to UTC. Ambiguous/nonexistent
local timestamps are rejected. `ResultTime` is retained as source text because the
service's Start/End rule does not establish its clock convention.

```sh
python -m src.graph ingest data/raw/eea/riga_pm25/*.parquet --revision 1 --source-timezone Etc/GMT-1 --validate-only
python -m src.graph ingest data/raw/eea/riga_pm25/*.parquet --revision 1 --source-timezone Etc/GMT-1
# Replay the same snapshot without changing its revision:
python -m src.graph ingest data/raw/eea/riga_pm25/*.parquet --revision 1 --source-timezone Etc/GMT-1
python -m src.graph episodes
```

Earlier verification used UTC only as a structural validation assumption, without
loading real observations. The documented fixed UTC+01 convention was established
before the first real import. Do not import the same naive files under another
timezone into this database: event times participate in stable identity.

Required measurement columns: Samplingpoint, Pollutant, Start, End, Value, Unit,
AggType, Validity. Pollutant must be 6001; aggregation hour/day; durations exactly
1/24 hours; UTC starts must be hour-aligned. Accepted unit spellings are `ug.m-3`,
`ug/m3`, `µg/m³`, normalized to ug/m3. Other units/periods or malformed identities
are rejected, rather than silently converted. Daily intervals are kept separate.

Source Validity other than 1, missing/nonfinite/unparseable values, placeholders
-999/999 (also excluded by script 09), and negative readings are retained but marked
analytically invalid. Negative valid readings are not clamped to zero. Raw text is
preserved. Nonfinite numeric properties are omitted. Missing structural fields are
rejected; a missing Value is represented by an explicit null Value column.

## Geography contracts

No real boundaries, coordinates, adjacency or verified district mappings were present.
The metadata coordinate columns are empty; script 04 can fetch station locations but
its output is absent. Real observations load without district relationships.

UTF-8 CSV contracts (examples under tests/fixtures/synthetic):

| File | Required columns |
|---|---|
| Districts | id,name,provenance |
| Mappings | sensor_id,district_id,provenance |
| Neighbours | district_a,district_b; optional shared_border_m |

IDs must be stable official IDs for real use; provenance identifies the authority,
version and verification method. Mappings require already ingested sensors and
existing districts. One current mapping per sampling point; historical relocation
is unsupported. A provided mapping replaces that sensor's prior link. Other mappings
and districts persist. Neighbour inputs are additive/upserts, not a full replacement;
removal of obsolete borders needs a reviewed migration. Self edges and duplicate or
reversed pairs in a file are rejected; reversing the orientation on a later replay
still merges the same stored relationship. A supplied border length must be finite
and positive. Never use synthetic rows as real Riga geography.

The importer consumes verified geography, it does not compute it. To prepare real
CSVs, obtain versioned official Riga neighbourhood polygons and authoritative station
coordinates, explicitly verify each sampling point's station association, transform
both to Latvia's projected EPSG:3059 (metres), and spatially join points to polygons.
Manually review boundary/ambiguous points. Define adjacency as a positive-length
shared boundary in this CRS; a corner touch alone is not adjacency. Preserve polygon
source/version and processing provenance in the delivered contracts. No GIS dependency
is needed to consume these CSVs.

## Episode definition and consistency

The project's analytical threshold is a PM2.5 **24-hour rolling mean >15 µg/m³**;
it is not an hourly legal limit. For an hourly measurement starting at t, the rolling
window uses the 24 measurements with starts t-23h through t, covering [t-23h,t+1h).
Its rolling value represents the output interval [t,t+1h). All 24 hours must be
consecutive, valid and present for the same sampling point. Equality to 15 is not
above threshold. No gap filling; daily values never enter these windows.

Consecutive qualifying output hours join into half-open episodes [start,end).
Missing/invalid hours break coverage and require 24 valid hours to qualify again.
Each Episode belongs to one sensor; IN_DISTRICT attaches it to that sensor's current
verified district. Multiple sensors can therefore yield overlapping episodes in the
same district. They are independent evidence, never averaged into a fictional district
reading. A district is active if any linked sensor episode is active.

Every accepted observation change (including late arrival, correction, invalidation)
or geography import atomically removes all derived `rolling24-v1` episodes and marks
Pipeline.episodes_dirty=true. Run `episodes` after ingestion; until then episode
queries return no materialized results, **not a clean-air conclusion**. Check:

```cypher
MATCH (p:Pipeline {id:'clean-air'}) RETURN p.episodes_dirty;
```

Rebuild reads all current hourly observations and replaces all episodes atomically
under the same write lock. It includes every sensor, including unmapped ones, and
corrects all subsequent windows. Episode IDs hash method, sensor and interval.
Rebuild is deterministic and safe to repeat; readers see a committed snapshot.
This complete, in-memory, single-transaction rebuild is appropriate for the prototype;
it blocks ingestion and is not intended for national-scale history. External writes
bypassing the CLI can invalidate these guarantees.

## Synthetic demo

```sh
python -m tests.make_demo
python -m src.graph ingest /tmp/clean-air-synthetic.parquet --revision 1
python -m src.graph geography --districts tests/fixtures/synthetic/districts.csv --mappings tests/fixtures/synthetic/mappings.csv --neighbours tests/fixtures/synthetic/neighbours.csv
python -m src.graph episodes
python -m src.graph query cypher/episodes.cypher --params '{"district":"synthetic:A","from":"2025-01-01T00:00Z","to":"2025-01-04T00:00Z"}'
python -m src.graph query cypher/neighbours.cypher --params '{"district":"synthetic:A"}'
python -m src.graph query cypher/overlaps.cypher --params '{"from":"2025-01-01T00:00Z","to":"2025-01-04T00:00Z"}'
python -m src.graph query cypher/active.cypher --params '{"at":"2025-01-02T00:00Z"}'
python -m src.graph query cypher/groups.cypher --params '{"at":"2025-01-02T00:00Z"}'
python -m src.graph query cypher/raw_rolling.cypher --params '{"sensor":"EEA:SYNTHETIC/A","from":"2025-01-01T00:00Z","to":"2025-01-04T00:00Z"}'
```

Demo: 96 observations, 96 initial revision nodes, two synthetic sensors, two districts,
one adjacency. Replay imports 0 and reports 96 unchanged, with unchanged graph counts.
Each sensor has one episode [2025-01-01T23:00Z,2025-01-03T00:00Z), lasting 25 hours.
The overlap query returns one 90,000-second overlap. At Jan 2 midnight, two districts
are active in one connected group. Raw rolling returns 25 qualifying hourly rows per
sensor, whose contiguous union equals the episode.

Episode/overlap queries return sensor-level results. Canonical district ordering and
DISTINCT prevent reversed/path duplicates; separate sensor-pair overlaps are
intentionally separate rows and must not be summed as district duration. Active and
groups queries consolidate district IDs across sensors. Overlaps are clipped to the
requested time window. Touching endpoints have zero overlap and are excluded.
All query windows must satisfy from < to. Groups uses plugin-free path enumeration,
including isolated active districts, and is feasible only for a small district graph.
Raw rolling scans the preceding 23 hours even when they are outside the output window.
The CLI query runner prints JSON rows; files can also run in Browser after setting
matching parameters with `:param`.

## Verification and presentation

```sh
python -m unittest discover -v
RUN_NEO4J_INTEGRATION=1 python -m unittest tests.test_neo4j_integration -v
```

The integration suite creates a uniquely named disposable container on a random
localhost Bolt port, applies schema, tests real MERGE/revision behavior and executes
every analytical Cypher query. It removes only its own container and anonymous volume;
it never resets the developer database. Docker must be installed/running and able to
pull the pinned image. No mocks are substituted for the database.

Implementation-session results are recorded in `docs/graph_test_results.md`.

Presentation: “I connected our existing EEA files to Neo4j without changing the
collection pipeline. Stable IDs make replay safe, and ordered revisions preserve
corrections. I calculate episodes separately for each sampling point using 24 complete
valid hours, then use district adjacency and time overlap to find connected pollution
patterns. Geography is explicit and verified; our current demonstration uses clearly
synthetic districts until official inputs are supplied.”

## Current Desktop data and useful queries

The dedicated project database now contains both the synthetic demo and the two
checked-in real EEA series: 38,350 real observations, plus 96 synthetic observations.
There are 139 real sensor episodes and 2 synthetic episodes. The real sensors have
no district links, so district queries currently demonstrate synthetic geography only.

To show a manageable selection of **real** episodes in Desktop Query:

```cypher
MATCH p=(s:Sensor)-[:HAS_EPISODE]->(e:Episode)
WHERE s.sampling_point STARTS WITH 'LV/'
RETURN p LIMIT 20;
```

To inspect the real measurement coverage without synthetic rows:

```cypher
MATCH (s:Sensor)-[:OBSERVED]->(o:Observation)
WHERE s.sampling_point STARTS WITH 'LV/'
RETURN s.sampling_point AS sampling_point, o.agg AS aggregation,
       count(o) AS records, min(o.start) AS first, max(o.start) AS last;
```

The contribution's collection inputs are unchanged from origin/main at `67b10f7`;
a fresh fetch found no additional upstream commits. Remaining external prerequisites
are verified real geography and Docker if the pinned Community/Compose deployment
must be tested. The timezone question for the checked-in files is now resolved above.

### Geography follow-up

Official neighbourhood geometry is now available and loaded: 58 real districts and
109 shared-border neighbour relationships. See [real geography preparation](geography_setup.md)
for the source snapshot, reproducible commands, GIS tests and exact sensor metadata
still needed. Earlier references to unavailable boundaries describe the initial
checkout. Real sensor placement remains unresolved; the current repository also lacks
hourly coverage from multiple districts needed for real adjacent-district overlaps.

### Provisional location display

To view the known daily station's historical Centrs candidate, use the dedicated
`candidate-locations` command and `cypher/location_review.cypher`, documented in
[the geography guide](geography_setup.md#display-provisional-historical-evidence-in-neo4j).
These CANDIDATE_LOCATED_IN links are review evidence and remain excluded from all
episode/district analysis. The hourly sampling point remains unassigned.
