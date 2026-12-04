"""Run from repository root: python -m src.graph --help."""
import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase

from .model import neighbour_pairs, normalize, normalize_candidate_mapping, CANDIDATE_FIELDS, SOURCES
from .store import ROOT, geography, ingest_batch, rebuild, candidate_locations


def csv_rows(path, fields):
    with open(path, newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        if not set(fields) <= set(reader.fieldnames or []):
            raise ValueError(f'{path}: required columns {fields}')
        rows = list(reader)
    if any(not row[k].strip() for row in rows for k in fields):
        raise ValueError(f'{path}: empty required field')
    return [{k: row[k] for k in fields} for row in rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('schema')
    ing = sub.add_parser('ingest')
    ing.add_argument('files', nargs='+')
    ing.add_argument('--revision', type=int, required=True)
    ing.add_argument('--source-timezone')
    ing.add_argument('--batch-size', type=int, default=500)
    ing.add_argument('--metadata', default='data/processed/latvia_pm25_metadata.csv')
    ing.add_argument('--validate-only', action='store_true')
    ing.add_argument('--source', choices=SOURCES, default='EEA',
                     help='data source of the files; part of every sensor and observation id')
    sub.add_parser('episodes')
    geo = sub.add_parser('geography')
    for flag in ('districts', 'mappings', 'neighbours'):
        geo.add_argument('--'+flag, required=True)
    candidate = sub.add_parser('candidate-locations', help='Import provisional location evidence; excluded from analysis')
    candidate.add_argument('--file', required=True)
    query = sub.add_parser('query')
    query.add_argument('file')
    query.add_argument('--params', default='{}', help='JSON object')
    args = parser.parse_args()
    driver = None
    def session():
        nonlocal driver
        if driver is None:
            driver = GraphDatabase.driver(os.getenv('NEO4J_URI', 'bolt://127.0.0.1:7687'),
                auth=(os.getenv('NEO4J_USER', 'neo4j'), os.environ['NEO4J_PASSWORD']))
        return driver.session(database=os.getenv('NEO4J_DATABASE', 'neo4j'))
    try:
        if args.command == 'ingest':
            if args.batch_size < 1 or args.revision < 0:
                parser.error('batch-size must be positive; revision nonnegative')
            meta = {}
            for row in csv_rows(args.metadata, ['SamplingPoint', 'AirQualityStation']):
                meta['LV/'+row['SamplingPoint'].removeprefix('LV/')] = row['AirQualityStation']
            counts, batch, errors = Counter(), [], []
            def flush():
                if args.validate_only:
                    counts['validated'] += len(batch)
                else:
                    with session() as s:
                        counts.update(s.execute_write(ingest_batch, batch))
                batch.clear()
            for filename in args.files:
                for index, row in enumerate(pd.read_parquet(filename).to_dict('records')):
                    try:
                        batch.append(normalize(row, args.revision, args.source_timezone, filename, meta, args.source))
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        counts['rejected'] += 1
                        if len(errors) < 20:
                            errors.append(f'{filename}:{index}: {exc}')
                    if len(batch) >= args.batch_size:
                        flush()
            if batch:
                flush()
            print(json.dumps({'counts': {k: counts[k] for k in
                ['imported','unchanged','updated','stale','conflicting','rejected','validated']},
                'first_errors': errors}, indent=2))
            return 2 if counts['rejected'] or counts['conflicting'] else 0
        with session() as s:
            if args.command == 'schema':
                for statement in (ROOT/'cypher/schema.cypher').read_text().split(';'):
                    if statement.strip():
                        s.run(statement).consume()
            elif args.command == 'episodes':
                print(json.dumps({'episodes': s.execute_write(rebuild)}))
            elif args.command == 'geography':
                districts = csv_rows(args.districts, ['id','name','provenance'])
                mappings = csv_rows(args.mappings, ['sensor_id','district_id','provenance'])
                with open(args.neighbours, newline='') as f:
                    edges = neighbour_pairs(list(csv.DictReader(f)))
                if len({d['id'] for d in districts}) != len(districts):
                    raise ValueError('duplicate district')
                if len({m['sensor_id'] for m in mappings}) != len(mappings):
                    raise ValueError('multiple mappings per sensor')
                s.execute_write(geography, districts, mappings, edges)
            elif args.command == 'candidate-locations':
                candidates = [normalize_candidate_mapping(row) for row in csv_rows(args.file, CANDIDATE_FIELDS)]
                if len({row['id'] for row in candidates}) != len(candidates):
                    raise ValueError('duplicate candidate evidence')
                print(json.dumps({'provisional_locations': s.execute_write(candidate_locations, candidates)}))
            elif args.command == 'query':
                for row in s.run(Path(args.file).read_text(), **json.loads(args.params)):
                    print(json.dumps(row.data(), default=str))
    finally:
        if driver:
            driver.close()


if __name__ == '__main__':
    raise SystemExit(main())
