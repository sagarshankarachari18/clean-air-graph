# Testing and Evaluation Plan

Role 3 (Replay, Dashboard & Evaluation). Status for Progress 1, 2 December 2026.

## 1. Goals

The evaluation checks three things:

1. **Correctness of the pipeline.** Observations are stored once, corrections are applied
   in revision order, and replaying the same data changes nothing.
2. **Correctness of the analysis.** Stored `Episode` nodes match an independent calculation
   from the raw hourly observations, and district and neighbour queries return the
   expected districts.
3. **Performance.** Answers the project's additional research question: are precomputed
   episodes faster to query than raw hourly observations?

## 2. Test data

| Data | Purpose |
|---|---|
| Real EEA hourly PM2.5, sampling point `SPO-LV0RKR9_06001_101` (2022–2025, 35,064 rows) and daily `_100` (2013–2021, 3,286 rows) | Realistic volume, real gaps and invalid values |
| Synthetic data from `src/replay/generate_fake_data.py` (10 sensors, 30 days, 7,118 rows) | Known expected results, district and neighbour analysis |

The real hourly station has no verified district yet, so district-level queries can only
be checked on synthetic data for now.

The synthetic data uses the same Parquet columns as the EEA files and a fixed random seed.
Each synthetic sensor lies inside its real Riga district (checked against the official
boundaries). It contains:

- 5 pollution events that spread between real neighbouring districts, giving 14 expected episodes
- one clean control district (Āgenskalns) and one isolated episode (Imanta)
- a 3-hour gap inside an episode (Teika), which must split it into two episodes
- missing hours, an 18-hour outage, invalid `-999` records, and 20 corrected values in a revision 2 file

## 3. Environment

- Neo4j 5.26 Community in Docker (`compose.yaml`), Windows 11, Docker Desktop
- Python 3.14 with `requirements-geography.txt` (also checked on Python 3.12)

## 4. Test cases and results

Results from 29 November 2026.

### 4.1 Automated tests

| ID | Test | Command | Result |
|---|---|---|---|
| A1 | Role 2 model tests: identity, revisions, timezone, episodes, geography | `python -m unittest discover -v` | 15 pass |
| A2 | Replay and synthetic data tests: ordering, time window, timezone, live-mode batches, expected episodes, corrections, sensors inside districts | `python -m unittest tests.test_replay -v` | 10 pass |
| A3 | Neo4j integration test in a throwaway Docker container | `RUN_NEO4J_INTEGRATION=1 python -m unittest tests.test_neo4j_integration -v` | **Fails** with the 30 s connection wait (see issue I1); passes with a 120 s wait |
| A4 | Dashboard without a database shows a clear error | `python -m unittest tests.test_dashboard -v` | pass |
| A5 | Dashboard on the synthetic demo, 17 Oct 12:00: 3 active districts, the group Centrs · Grīziņkalns · Purvciems, 5 episodes, 6 neighbour overlaps | `RUN_DASHBOARD_INTEGRATION=1 python -m unittest tests.test_dashboard -v` | pass |

All together: 27 tests, 25 pass without a database, and the 2 database tests (A3, A5) are opt-in.

### 4.2 Pipeline correctness (synthetic data, clean database)

| ID | Step | Expected | Result |
|---|---|---|---|
| P1 | Replay revision 1 as a stream | 7,118 observations, 14 episodes | 7,118 imported, 14 episodes |
| P2 | Replay revision 2 (corrections) | 20 updated, episodes unchanged | 20 updated, 14 episodes |
| P3 | Replay revision 1 again | nothing changes, corrections are kept | 7,098 unchanged, 20 stale |
| P4 | Replay revision 2 again | nothing changes | 20 unchanged |
| P5 | Same files loaded with `python -m src.graph ingest` instead of replay | identical graph | identical nodes, relationships, observation values and revisions, and episodes |
| P6 | EEA file without `--source-timezone` | refused, nothing stored | all rows rejected |
| P7 | All commands of the README section "Role 3: how to run", in Docker | no errors, 14 episodes | as expected |
| P8 | Normal replay, while a second process checks the episode count 5 times per second | episodes are missing during the stream (deleted on every change, see I4) | no episode seen during the stream |
| P9 | `--live-episodes` replay of 3 days, checked the same way | episodes never missing after they first appear | 965 checks, never missing; count grew 3 → 7 → 8 |
| P10 | Real EEA data, January 2024, at 24 hours of data per second | 744 records in about 31 s | 744 imported in 31.0 s |

### 4.3 Real data (EEA)

| ID | Step | Expected | Result |
|---|---|---|---|
| R1 | Validate both files | no rejected rows | 38,350 validated, 0 rejected |
| R2 | Ingest revision 1 | 38,350 observations | 38,350 imported (398 s) |
| R3 | Ingest the same files again | nothing changes | 38,350 unchanged (267 s) |
| R4 | Rebuild episodes | 139 episodes | 139 |
| R5 | Geography | 58 districts, 109 neighbour pairs | 58 / 109 |
| R6 | Stored episodes vs `cypher/raw_rolling.cypher`, 4 windows | same hours | 2 windows match, 2 differ by 5 hours in total (see issue I2) |

### 4.4 District and neighbour analysis (synthetic data)

| ID | Query | Expected | Result |
|---|---|---|---|
| D1 | `episodes.cypher`, Centrs, October | 2 episodes | 2 |
| D2 | `active.cypher`, 17 Oct 12:00 | Centrs, Grīziņkalns, Purvciems (Teika is in its data gap) | as expected |
| D3 | `groups.cypher`, 17 Oct 12:00 | one connected group of those 3 districts | as expected |
| D4 | `overlaps.cypher`, October | overlaps only between real neighbours, none for Imanta | 13 overlaps, none for Imanta |

## 5. Issues found

| ID | Issue | Impact | Suggested fix |
|---|---|---|---|
| I1 | The integration test waits at most 30 s for Neo4j, but the container needs about 25 s to start plus the time before the wait loop begins | Test always fails on Docker Desktop for Windows | Wait up to 120 s |
| I2 | `raw_rolling.cypher` uses `avg()` in floating point. Five hours with a 24 h mean of exactly 15.0 come out as `15.000000000000002` and pass the "strictly above 15" rule | The reference check reports false differences; the stored episodes are correct | Round before comparing, e.g. `round(mean, 6) > 15`, in both the Cypher check and the Python rule |
| I3 | The real hourly station has no verified district | District queries return nothing on real data | Verify the station location (Role 1) |
| I4 | Every changed observation deletes all episodes until the next rebuild (by design in Role 2) | During a normal replay a dashboard sees no episodes | Fixed on the replay side: `--live-episodes` writes each data hour and the rebuild in one transaction |

## 6. Performance evaluation

Research question: are precomputed episodes faster to query than the raw hourly observations?

Measured with `python -m src.replay.benchmark` on the real hourly sensor (35,064 observations),
windows starting 2024-01-01, median of 3 runs after one warm-up run:

| Time window | Raw calculation (`raw_rolling.cypher`) | Stored episodes | Speed-up | Qualifying hours (raw / episodes) |
|---|---|---|---|---|
| 1 day | 1.501 s | 0.0052 s | 288× | 0 / 0 |
| 7 days | 9.999 s | 0.0047 s | 2,125× | 50 / 50 |
| 30 days | 41.563 s | 0.0072 s | 5,792× | 91 / 91 |
| 90 days | 125.064 s | 0.0101 s | 12,392× | 332 / 328 |

The raw query grows with the window size, while the episode query stays almost constant.
The 4 extra raw hours in the 90-day window are the hours with a mean of exactly 15.0 (issue I2).
The cost of precomputing is the episode rebuild: 24 s for all real data.

Loading speed: batch ingest stores about 96 records per second. Replay writes one record per
transaction, about 26 records per second on a first load and 64 per second when nothing
changes. With 10 sensors, a normal replay keeps up with about 1.6 hours of data per second,
and `--live-episodes` with about 1.2, because it rebuilds all episodes every data hour.
With the single real hourly sensor, 24 hours of data per second is no problem.

Plan for the final evaluation:

- repeat each query 10 times after a warm-up run and report the median
- add a 1-year window and windows in other years
- compare district-level questions (active districts, neighbour overlaps) on episodes vs raw data
- record the Neo4j version, data size and machine

## 7. Not yet covered

- visual checks of the dashboard in a browser (the automated tests check the data it shows)
- real district-level analysis, which needs a verified station location and more hourly stations
- Sensor.Community data, which is not collected yet
