# Graph Model, Geography and Pollution Episodes

## 1. Introduction

This section describes how we turned the prepared air-quality data and Riga's
neighbourhood boundaries into a Neo4j graph, how pollution episodes are calculated, and
how sensors are placed in districts. It builds on the data collection and cleaning
described in [the data quality audit](data_quality_audit.md), and its results are used by
the replay, dashboard and evaluation work described in [the testing plan](testing_plan.md).

Our aim was a graph that can answer the project's research question: *how can a
spatiotemporal graph database support the identification and analysis of air-pollution
episodes across geographically connected neighbourhoods?* That requires three things in
one model: measurements over time, the districts where sensors are located, and which
districts border each other.

## 2. Graph data model

The graph has six node types and six relationship types:

```text
(Sensor)-[:OBSERVED]->(Observation)-[:HAS_REVISION]->(ObservationRevision)
(Sensor)-[:LOCATED_IN]->(District)
(District)-[:NEIGHBOUR_OF]->(District)
(Sensor)-[:HAS_EPISODE]->(Episode)-[:IN_DISTRICT]->(District)
(Sensor)-[:CANDIDATE_LOCATED_IN]->(District)     review only, never used in analysis
(Pipeline)                                        bookkeeping: lock and "episodes out of date" flag
```

| Node | Represents | Key properties |
|---|---|---|
| `Sensor` | One sampling point (EEA) or one low-cost sensor (Sensor.Community) | `id`, `source`, `station_id` |
| `Observation` | One hourly or daily PM2.5 value | `start`, `end` (UTC), `value`, `valid`, `invalid_reason` |
| `ObservationRevision` | An unchanged copy of every accepted version of an observation | `revision`, `fingerprint`, source file |
| `District` | One of Riga's 58 official neighbourhoods (*apkaimes*) | `id`, `name`, `provenance` |
| `Episode` | A continuous period of elevated PM2.5 at one sensor | `start`, `end`, `threshold`, `method` |

**Identifiers.** Every ID is built from the data itself, not from load order, so loading
the same file twice changes nothing.
- A sensor ID combines the source and the sensor's own ID, for example
  `EEA:LV/SPO-LV0RKR9_06001_101` or `SENSOR_COMMUNITY:19119`. Keeping the source in the ID
  means low-cost sensors can never be mistaken for official EEA stations.
- An observation ID is a hash of source, sampling point, pollutant, aggregation type and
  UTC start time.
- A district ID comes from the neighbourhood's official apkaimes.lv link, for example
  `GEO_RIGA:brasa`, not from a row number that could change.

Unique constraints protect all IDs, and indexes on observation and episode start and end
times support time-window queries.

**Corrections.** The EEA republishes corrected data. Each import is labelled with a
revision number. A newer revision updates the observation, while every earlier version is
kept as an `ObservationRevision`, so the history of a value is never lost. The importer
reports each row as imported, unchanged, updated, stale (an older revision) or conflicting
(the same revision with different content); conflicting rows are not written.

## 3. Loading the data

Both sources go through the same normalisation code:

- **Time.** All times are stored in UTC. EEA Parquet files use a fixed UTC+1 offset
  without daylight saving, so they are loaded with an explicit `Etc/GMT-1` time zone.
  Sensor.Community archive times are already UTC. A file without time-zone information
  is rejected unless a time zone is given, so no time is silently guessed.
- **Validity.** Values marked invalid by the source, missing or non-numeric values,
  placeholders (-999 and 999) and negative values are stored but marked invalid with the
  reason. They are kept so that gaps stay visible, but they never count towards an episode.
- **Sensor.Community conversion.** Sagar's hourly averages are converted into the same
  columns as the EEA files. Hours with too few readings (fewer than 6) or no readings are
  kept as invalid hours.

Current contents of the graph (real data only):

| Source | Sensors | Observations | Valid | Period |
|---|---|---|---|---|
| EEA, daily | 1 | 3,286 | 2,939 | 2013–2021 |
| EEA, hourly | 1 | 35,064 | 34,354 | 2022–2025 |
| Sensor.Community, hourly | 8 | 5,568 | 4,393 | 1–29 Nov 2026 |

All rows passed validation, none were rejected, and loading the same files a second time
reported every row as unchanged.

## 4. Pollution episodes

We define a pollution episode as a period in which the **24-hour rolling mean of PM2.5 is
above 15 µg/m³**. The value 15 µg/m³ is the WHO 2021 guideline for 24-hour PM2.5 exposure;
it is used here as an analytical threshold, not as a legal limit.

The rule, applied separately to each sensor's hourly data:
1. For each hour *t*, take the 24 hourly values from *t − 23 h* to *t*.
2. The window counts only if all 24 hours are present, consecutive and valid. Missing or
   invalid hours are never filled in; they break the window.
3. If the mean is above 15 (exactly 15 does not count), hour *t* is polluted.
4. Consecutive polluted hours are joined into one episode, from its first hour to the end
   of its last hour.

Daily values never enter the hourly windows. Each episode belongs to one sensor and is
linked to that sensor's district with `IN_DISTRICT` if the sensor has one. Sensors in the
same district are never averaged into a single "district value"; a district counts as
polluted when any of its sensors has an active episode.

Episodes are **derived data**. Any change to observations or geography deletes all episodes
and marks them out of date, and the `episodes` command recalculates them in one transaction.
This prevents queries from mixing old episodes with new data.

**A rounding issue we found and fixed.** For five hours in the real data the 24-hour mean
is exactly 15.0. Cypher's `avg()` returned `15.000000000000002` for those hours, so an
independent check query counted them as polluted while the Python rule did not. Both now
round the mean to 6 decimals before comparing (PR #3). The stored episodes did not change.

## 5. Riga's geography

**Source.** The district boundaries are the official *Rīgas apkaimes* dataset published by
Rīga City Council on data.gov.lv (CC BY 4.0), downloaded on 29 November 2026 as a
GeoPackage. Its SHA-256 hash is recorded so the exact file can be verified. It contains 58
neighbourhoods covering 303.8 km². These are neighbourhoods, not administrative districts,
but we use the label `District` in the graph.

**Coordinate system.** The file uses EPSG:10306 (LKS-2020 / Latvia TM), a projected system
in metres. We use it directly, so all distances and border lengths are in metres.
Sensor coordinates in WGS84 are transformed into this system before any comparison.

**Neighbours.** Two districts are neighbours if their boundaries share a border of
positive length. We compute the exact intersection of each pair of boundaries, with no
buffer or snapping, and store its length as `shared_border_m` on the `NEIGHBOUR_OF`
relationship. Districts that touch only at a single point are not neighbours.

| Result | Value |
|---|---|
| Districts | 58 |
| Neighbour pairs | 109 |
| Corner-only contacts excluded | 8 |
| Average shared border | 1,625 m |
| Neighbours per district | 1 to 8, average 3.8 (most: Jugla, 8) |

The boundaries are a 2026 snapshot. Applying them to data from 2013–2025 is a
retrospective classification; historical boundary changes are not modelled.

## 6. Placing sensors in districts

A sensor is linked to a district (`LOCATED_IN`) only when its position is reliable enough.
The rules:
- The point must lie strictly inside exactly one district polygon.
- It must be more than **100 m** from that district's boundary. Closer points are held
  for manual review, because small coordinate errors could put them in the neighbouring
  district.
- Sensor.Community owners can hide their exact position. The API then rounds coordinates to
  3 decimals, which can move a point by up to 65 m at Riga's latitude. For these sensors
  the margin is therefore **165 m**.
- A sensor inside the margin can be assigned only by a recorded manual review (who, when,
  and the evidence). A review can only confirm the district the geometry gives; it cannot
  move a sensor to another district.

### EEA station

The EEA metadata gives no coordinates for station STA-LV0RKR9, and the hourly sampling
point `_101` has no station link at all. An official LVĢMC report from 2021 lists
coordinates for LV0RKR9 that would place it in Centrs, about 180 m from the boundary, but
the report does not state the coordinate system or confirm the location for the whole
period. We therefore store this only as a provisional `CANDIDATE_LOCATED_IN` relationship,
which is excluded from all analysis, and are requesting the station metadata from LVĢMC.
Until then, the 139 EEA episodes are not linked to a district.

### Sensor.Community sensors

| Sensor | Location accuracy | Result | Distance to boundary |
|---|---|---|---|
| 24607 | exact | Ziepniekkalns | 1,177 m |
| 19119 | approximate | Brasa | 351 m |
| 98755 | approximate | Voleri | 427 m |
| 59265 | exact | Purvciems, after manual review | 48 m |
| 27269, 40152, 57947, 96368 | mixed | outside Riga | — |

Sensor 59265 is 48 m from the boundary with Teika. We checked its position on
OpenStreetMap: it is on a residential building entirely on the Purvciems side, so it was
assigned to Purvciems with that review recorded.

## 7. Analysis queries

| Query | Question it answers |
|---|---|
| `active.cypher` | Which districts have an active episode at a given hour? |
| `groups.cypher` | Which connected groups of neighbouring districts are polluted at the same time? |
| `overlaps.cypher` | When did episodes in neighbouring districts overlap, and for how long? |
| `neighbours.cypher` | Which districts border a given district? |
| `episodes.cypher` | Which episodes occurred in a district during a period? |
| `raw_rolling.cypher` | Independent check: recalculates polluted hours directly from raw observations |

The neighbourhood queries follow `NEIGHBOUR_OF` relationships rather than computing
geometry at query time, which is where a graph database fits this problem: "which
neighbouring districts were polluted at the same time" becomes a short path pattern
between `District` nodes and their `Episode` nodes.

## 8. Results

**EEA hourly station (2022–2025).** 139 episodes totalling 3,557 hours, between
8 January 2022 and 18 December 2025. The longest lasted 180 hours (7.5 days).

**Sensor.Community (November 2026).** 9 episodes totalling 236 hours. The clearest finding
is a shared event on **11–12 November 2026**:

| Sensor | Location | Episode (UTC) | Hours |
|---|---|---|---|
| 57947 | east, just outside Riga | 11 Nov 07:00 to 12 Nov 17:00 | 34 |
| 40152 | west, outside Riga | 11 Nov 09:00 to 12 Nov 20:00 | 35 |
| 19119 | **Brasa** | 11 Nov 10:00 to 12 Nov 17:00 | 31 |
| 27269 | south-east, just outside Riga | 11 Nov 12:00 to 12 Nov 17:00 | 29 |

Sensors on opposite sides of the city crossed the threshold within five hours of each
other, every pair overlapped for at least 29 hours, and three episodes ended in the same
hour. This suggests one city-wide pollution event rather than a local source. The Brasa
episode is the project's first episode linked to a real Riga district.

**The neighbour question is not yet answered with real data.** The four located sensors are
in Brasa, Ziepniekkalns, Voleri and Purvciems, and none of these districts border each
other, so `overlaps.cypher` returns no real neighbouring pairs. The full chain of queries
works on the synthetic demonstration data; answering the question with real data needs
sensors in neighbouring districts.

**Performance.** Kirill's benchmark ([testing plan](testing_plan.md)) compared stored
episodes with recalculating them from raw observations for one sensor. The raw calculation
took from 1.5 s for 1 day to 125 s for 90 days, while the stored-episode query stayed
between 0.005 and 0.010 s, up to about 12,000 times faster. The cost is the episode
rebuild, about 24 s for all real data. The small difference in qualifying hours in that
benchmark was the rounding issue described in section 4.

## 9. Verification

- Unit tests (20 passing; the optional Neo4j integration test is skipped by default) cover time normalisation, identifiers, revisions, validity
  rules, the episode rule including the exact-15 case and gaps, the neighbour rule
  including corner contacts, sensor placement margins, manual reviews and the
  Sensor.Community conversion.
- An optional integration test starts a disposable Neo4j instance and checks the full
  lifecycle: loading, replaying, corrections, episode rebuilds and every analysis query.
- On the live database, loading each source twice gave identical counts, and episode
  counts matched the offline calculation (139 EEA, 9 Sensor.Community).
- Kirill reproduced our results independently with Docker: 38,350 observations, 139
  episodes, 58 districts and 109 neighbour pairs.

## 10. Limitations

- **Missing station location.** The EEA station has no verified coordinates, so its long
  time series cannot yet be analysed by district.
- **No neighbouring sensors.** The located sensors are in four districts that do not border
  each other, so real neighbour overlaps cannot be shown yet.
- **Different periods.** EEA data ends in December 2025 and the Sensor.Community data covers
  November 2026, so the low-cost sensors cannot be compared with the reference station.
- **Low-cost sensors.** Sensor.Community SDS011 sensors are not reference instruments and
  tend to over-read in high humidity. We keep them as a separate source and do not combine
  their values with EEA measurements.
- **Approximate locations.** Five of the eight sensors have rounded coordinates. The extra
  margin handles this, but those placements remain less certain.
- **Static boundaries.** 2026 boundaries are applied to earlier data.
- **Threshold choice.** The 15 µg/m³ 24-hour threshold follows the WHO guideline; a
  different threshold would give different episodes.

## 11. Next steps

1. Add Sensor.Community sensors in neighbouring districts, for example Centrs, Avoti,
   Grīziņkalns and Teika around Brasa, and rerun the pipeline.
2. Run `overlaps.cypher` and `groups.cypher` on real data to answer the research question.
3. Link the EEA station to its district once LVĢMC confirms its location.
4. Show the Sensor.Community sensors as points on the dashboard map.
