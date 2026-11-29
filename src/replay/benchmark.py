"""Compare query time: stored Episode nodes vs the raw calculation from hourly observations.

This answers the project's additional research question. For each time window it runs
cypher/raw_rolling.cypher (raw hourly observations) and a query on stored episodes,
repeats each one and reports the median time.

Run from the project root, after loading data and building episodes:
    python -m src.replay.benchmark --sensor EEA:LV/SPO-LV0RKR9_06001_101 --start 2024-01-01
"""

import argparse
import csv
import os
import statistics
import time
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[2]
RAW_QUERY = (ROOT / "cypher" / "raw_rolling.cypher").read_text()
EPISODE_QUERY = """
MATCH (:Sensor {id: $sensor})-[:HAS_EPISODE]->(e:Episode)
WHERE e.start < datetime($to) AND e.end > datetime($from)
RETURN e.start AS start, e.end AS end
ORDER BY start
"""


def parse_args():
    parser = argparse.ArgumentParser(description="Benchmark episode queries against raw observations.")
    parser.add_argument("--sensor", default="EEA:LV/SPO-LV0RKR9_06001_101")
    parser.add_argument("--start", default="2024-01-01", help="start of every window (UTC)")
    parser.add_argument("--windows", default="1,7,30,90", help="window lengths in days, comma separated")
    parser.add_argument("--repeats", type=int, default=3, help="timed runs per query, after one warm-up run")
    parser.add_argument("--out", type=Path, help="optional CSV file for the results")
    return parser.parse_args()


def timed(session, query, params):
    started = time.perf_counter()
    rows = session.run(query, params).data()
    return time.perf_counter() - started, rows


def measure(session, query, params, repeats):
    """One warm-up run, then `repeats` timed runs. Returns (times, rows)."""
    _, rows = timed(session, query, params)
    times = [timed(session, query, params)[0] for _ in range(repeats)]
    return times, rows


def episode_hours(episodes, window_from, window_to):
    """Hours covered by stored episodes inside the window, to compare with the raw query."""
    hours = 0
    for e in episodes:
        start = max(e["start"].to_native(), window_from)
        end = min(e["end"].to_native(), window_to)
        hours += max(0, (end - start).total_seconds() / 3600)
    return int(hours)


def main():
    args = parse_args()
    try:
        from dotenv import load_dotenv  # optional: read .env if python-dotenv is installed
        load_dotenv()
    except ImportError:
        pass

    driver = GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
    )
    results = []
    try:
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            observations = session.run("MATCH (:Sensor {id: $sensor})-[:OBSERVED]->(o) RETURN count(o) AS n",
                                       sensor=args.sensor).single()["n"]
            print(f"Sensor {args.sensor}: {observations} observations, {args.repeats} timed runs per query\n")

            for days in [int(d) for d in args.windows.split(",")]:
                window_from = pd.Timestamp(args.start, tz="UTC")
                window_to = window_from + pd.Timedelta(days=days)
                params = {"sensor": args.sensor, "from": window_from.isoformat(), "to": window_to.isoformat()}

                raw_times, raw_rows = measure(session, RAW_QUERY, params, args.repeats)
                episode_times, episode_rows = measure(session, EPISODE_QUERY, params, args.repeats)

                row = {
                    "window_days": days,
                    "raw_median_s": round(statistics.median(raw_times), 3),
                    "episodes_median_s": round(statistics.median(episode_times), 4),
                    "speedup": round(statistics.median(raw_times) / statistics.median(episode_times)),
                    "raw_hours": len(raw_rows),
                    "episode_hours": episode_hours(episode_rows, window_from.to_pydatetime(), window_to.to_pydatetime()),
                    "episodes": len(episode_rows),
                }
                results.append(row)
                print(f"{days:4d} days: raw {row['raw_median_s']:8.3f} s | episodes {row['episodes_median_s']:7.4f} s | "
                      f"{row['speedup']:6d}x faster | qualifying hours raw {row['raw_hours']}, "
                      f"episodes {row['episode_hours']}")
    finally:
        driver.close()

    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=list(results[0]))
            writer.writeheader()
            writer.writerows(results)
        print(f"\nSaved {args.out}")


if __name__ == "__main__":
    main()
