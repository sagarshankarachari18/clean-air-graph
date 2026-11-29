# Clean Air Graph
### A Spatiotemporal Graph Pipeline for Air Quality Analysis in Riga

## 1. Project Overview

Air quality is an important environmental factor that can vary across geographical areas and over time. Understanding these variations requires more than examining individual monitoring measurements; it also involves considering the geographical relationships between locations and the temporal patterns of recorded observations.

The **Clean Air Graph** project explores how graph database technology can be applied to analyse air-quality patterns across the neighbourhoods of Riga. The project focuses on PM2.5 measurements and uses a spatiotemporal graph model to connect monitoring stations, observations and geographical districts.

The main objective is to develop a reproducible data pipeline that transforms air-quality and geographical datasets into a graph representation using Neo4j.

## 2. Project Objectives

The project aims to:

- Collect and examine relevant air-quality data for Riga.
- Prepare and standardize environmental observations for analysis.
- Represent Riga neighbourhoods and their geographical relationships.
- Develop a graph data model using Neo4j.
- Identify pollution episodes based on PM2.5 measurements.
- Investigate temporal and geographical patterns through graph queries.
- Evaluate the correctness and performance of the developed solution.

## 3. Research Focus

The central research question is:

**How can a spatiotemporal graph database support the identification and analysis of air-pollution episodes across geographically connected neighbourhoods?**

An additional investigation considers whether precomputed pollution episodes can improve the efficiency of repeated temporal and neighbourhood-based graph queries compared with querying raw hourly observations.

## 4. Data Sources

The project plans to use the following sources:

| Source | Purpose |
|---|---|
| European Environment Agency (EEA) | Air-quality measurements |
| Riga Municipal Air Quality Monitoring | Local monitoring information |
| GEO RĪGA | Riga neighbourhood geographical boundaries |

The availability and completeness of PM2.5 measurements will be examined before conducting the planned analysis.

## 5. Technology Stack

The planned technologies include:

- **Python** – data collection, processing and pipeline implementation.
- **Neo4j** – graph database storage and querying.
- **Cypher** – graph query language.
- **Pandas** – data inspection and transformation.
- **GeoPandas / Shapely** – geographical data processing.
- **Streamlit** – interactive data presentation (planned).

## 6. Graph Data Model

The proposed graph model includes four main node types:

- `Sensor` – represents an air-quality monitoring station.
- `District` – represents a Riga neighbourhood.
- `Observation` – stores an individual air-quality measurement.
- `Episode` – represents a continuous period of elevated pollution according to the project's defined rules.

The model will use relationships such as:

- `LOCATED_IN`
- `OBSERVED`
- `IN_DISTRICT`
- `NEIGHBOUR_OF`

This structure is intended to connect environmental measurements with their spatial and temporal context.

## 7. Project Structure

```text
clean-air-graph/
│
├── data/
│   ├── raw/
│   └── processed/
│
├── src/
├── notebooks/
├── cypher/
├── dashboard/
├── docs/
├── tests/
│
├── README.md
├── requirements.txt
└── .gitignore
```

## 8. Project Documentation

Additional project documentation is maintained in the `docs/` directory.

- `data_sources.md` – overview of selected data sources and collection plans.
- `data_quality_testing.md` – data quality assessment and testing strategy.
- `testing_plan.md` – planned system testing activities (if maintained separately).

## 9. Expected Outcome

The expected outcome is a reproducible graph-based pipeline that stores air-quality observations and geographical relationships in Neo4j. The implementation will support the identification of pollution episodes and enable temporal and neighbourhood-based analysis through graph queries.

The final evaluation will consider data quality, correctness of the graph model, analytical query results and query performance.

---

*Project status: Under development.*

### Neo4j contribution

See [Neo4j setup and handoff](docs/neo4j_setup.md) for Docker, ingestion,
revision policy, synthetic demo, Cypher queries and tests. Existing scripts 01–10
remain the data-collection and inspection pipeline.

### Role 3: how to run

Replay streams observations into Neo4j one record at a time in event-time order, using
the same graph code as `python -m src.graph ingest`. Testing and evaluation results are in
[Testing and evaluation plan](docs/testing_plan.md). Run from the project root, with Neo4j
started as described in [Neo4j setup](docs/neo4j_setup.md):

```powershell
pip install -r requirements-geography.txt python-dotenv
python -m unittest discover -v

# Synthetic data in the EEA format (data/sample/), with known episodes
python -m src.replay.generate_fake_data

# Demo on an empty database: create the sensors, map them to districts, then stream
python -m src.graph schema
python -m src.replay.replay data/sample/synthetic_rev1.parquet --revision 1 --end 2026-10-01T01:00Z --no-episodes --speed 0
python -m src.graph geography --districts data/processed/geography/districts.csv --mappings data/sample/mappings.csv --neighbours data/processed/geography/neighbours.csv
python -m src.replay.replay data/sample/synthetic_rev1.parquet --revision 1 --speed 0
python -m src.replay.replay data/sample/synthetic_rev2.parquet --revision 2 --speed 0

# Real EEA data: times are UTC+1, so a source time zone is required
python -m src.replay.replay data/raw/eea/riga_pm25/SPO-LV0RKR9_06001_101.parquet --revision 1 --source-timezone Etc/GMT-1 --start 2024-01-01 --end 2024-02-01 --speed 24
```

`--speed` is hours of data per second (0 = no waiting), `--start` is included and `--end`
is excluded (UTC). Running the same file and revision again changes nothing.

Dashboard (map of districts with active episodes, PM2.5 per sensor, neighbour overlaps):

```powershell
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py
```

Live demo: "Follow replay" shows the latest hour in the database, so start from an empty
database: `docker compose down -v` deletes all local Neo4j data, then start it again with
`docker compose up -d --wait`. Run the first three
demo commands (schema, sensors, geography), start the dashboard, turn on "Follow replay"
and stream a few days with `--live-episodes`, which keeps episodes up to date during the
stream (about 1 hour of data per second with 10 sensors):

```powershell
python -m src.replay.replay data/sample/synthetic_rev1.parquet --revision 1 --start 2026-10-15 --end 2026-10-20 --speed 1 --live-episodes
```

Benchmark for the research question (stored episodes vs raw observations), on real data:

```powershell
python -m src.replay.benchmark --sensor EEA:LV/SPO-LV0RKR9_06001_101 --start 2024-01-01 --windows 1,7,30,90
```
