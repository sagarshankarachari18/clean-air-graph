"""Replay PM2.5 observations into Neo4j as a time-ordered stream, one record at a time.

Uses the Role 2 graph code (src/graph): the same normalization, ids, revisions and
MERGE logic as `python -m src.graph ingest`, so replay and ingest build the same graph.
Replay only adds the streaming part: event-time order, speed and a time window.

Run from the project root, for example:
    python -m src.replay.replay data/sample/synthetic_rev1.parquet --revision 1 --speed 24
    python -m src.replay.replay data/raw/eea/riga_pm25/SPO-LV0RKR9_06001_101.parquet \
        --revision 1 --source-timezone Etc/GMT-1 --start 2024-01-01 --end 2024-02-01 --speed 0
"""

import argparse
import os
import time
from collections import Counter
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase

from src.graph.model import normalize
from src.graph.store import ingest_batch, rebuild

DEFAULT_METADATA = Path("data/processed/latvia_pm25_metadata.csv")


def parse_args():
    parser = argparse.ArgumentParser(description="Replay observations into Neo4j as a stream.")
    parser.add_argument("files", nargs="+", type=Path, help="EEA-format Parquet files")
    parser.add_argument("--revision", type=int, required=True, help="snapshot revision, e.g. 1, then 2 for corrections")
    parser.add_argument("--source-timezone", help="for files without time zone, e.g. Etc/GMT-1 for EEA (UTC+1)")
    parser.add_argument("--speed", type=float, default=24, help="hours of data per second, 0 = no waiting")
    parser.add_argument("--start", help="first event time to include (UTC), e.g. 2026-10-01")
    parser.add_argument("--end", help="stop before this event time (UTC), e.g. 2026-10-08")
    parser.add_argument("--rebuild-every", type=float, default=0,
                        help="rebuild episodes every N hours of data during the stream, 0 = only at the end")
    parser.add_argument("--no-episodes", action="store_true", help="do not rebuild episodes at the end")
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA, help="EEA station metadata CSV")
    args = parser.parse_args()

    if args.speed < 0 or args.rebuild_every < 0:
        parser.error("--speed and --rebuild-every cannot be negative")
    if args.revision < 0:
        parser.error("--revision cannot be negative")
    return args


def load_station_metadata(path):
    """Sampling point -> station id, the same lookup as `src.graph ingest`."""
    if not path.exists():
        return {}
    metadata = pd.read_csv(path, encoding="utf-8-sig", usecols=["SamplingPoint", "AirQualityStation"])
    return {"LV/" + point.removeprefix("LV/"): station
            for point, station in zip(metadata["SamplingPoint"], metadata["AirQualityStation"])}


def utc(value):
    return pd.to_datetime(value, utc=True) if value else None


def load_records(files, revision, source_timezone=None, metadata=None, start=None, end=None):
    """Normalize every row, keep the [start, end) window and sort by event time.

    Returns (records, rejected). Rejected rows are ones the Role 2 model refuses,
    for example a wrong pollutant or a timestamp without a time zone.
    """
    start, end = utc(start), utc(end)
    records, rejected = [], []

    for path in files:
        for index, row in enumerate(pd.read_parquet(path).to_dict("records")):
            try:
                record = normalize(row, revision, source_timezone, str(path), metadata)
            except (ValueError, KeyError, TypeError, OverflowError) as error:
                rejected.append(f"{path}:{index}: {error}")
                continue
            event_time = pd.Timestamp(record["start"])
            if (start is None or event_time >= start) and (end is None or event_time < end):
                records.append(record)

    records.sort(key=lambda r: (pd.Timestamp(r["start"]), r["sensor_id"]))
    return records, rejected


def connect():
    try:
        from dotenv import load_dotenv  # optional: read .env if python-dotenv is installed
        load_dotenv()
    except ImportError:
        pass
    driver = GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
    )
    driver.verify_connectivity()
    return driver


def replay(session, records, speed, rebuild_every=0):
    """Send records one by one, waiting so that data time follows the speed."""
    counts = Counter()
    first_event = pd.Timestamp(records[0]["start"])
    next_rebuild = rebuild_every
    wall_start = time.monotonic()

    for number, record in enumerate(records, start=1):
        data_hours = (pd.Timestamp(record["start"]) - first_event).total_seconds() / 3600
        if speed > 0:
            wait = wall_start + data_hours / speed - time.monotonic()
            if wait > 0:
                time.sleep(wait)

        if rebuild_every and data_hours >= next_rebuild:
            counts["episode_rebuilds"] += 1
            session.execute_write(rebuild)
            next_rebuild += rebuild_every

        counts.update(session.execute_write(ingest_batch, [record]))

        if number % 1000 == 0:
            print(f"  {number}/{len(records)} records, data time {record['start']}")

    data_hours = (pd.Timestamp(records[-1]["start"]) - first_event).total_seconds() / 3600
    return counts, time.monotonic() - wall_start, data_hours


def main():
    args = parse_args()
    metadata = load_station_metadata(args.metadata)
    records, rejected = load_records(args.files, args.revision, args.source_timezone,
                                     metadata, args.start, args.end)
    for message in rejected[:10]:
        print("rejected:", message)
    if not records:
        print(f"No observations to replay ({len(rejected)} rejected).")
        return 2 if rejected else 0

    driver = connect()
    try:
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            print(f"Replaying {len(records)} records from {records[0]['start']} "
                  f"at speed {args.speed} hours/second")
            counts, seconds, data_hours = replay(session, records, args.speed, args.rebuild_every)
            if not args.no_episodes:
                counts["episodes"] = session.execute_write(rebuild)
    finally:
        driver.close()

    counts["rejected"] = len(rejected)
    print(f"Done in {seconds:.1f} s: {dict(counts)}")
    if args.speed > 0 and seconds > 0 and data_hours / seconds < args.speed * 0.9:
        print(f"Note: the database kept up with {data_hours / seconds:.1f} hours/second, "
              f"slower than the requested {args.speed}.")
    return 2 if rejected or counts["conflicting"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
