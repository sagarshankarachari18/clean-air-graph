"""Convert Sensor.Community hourly PM2.5 averages into the EEA Parquet columns used by ingest.

Input is the complete hourly timeline from src/scripts/24_create_complete_sensor_hourly.py
(sensor_id,hour,mean_p2,reading_count,...,is_valid,validity_reason). Sensor.Community
archive timestamps are UTC, so the naive `hour` values are written as UTC-aware times
and ingest needs no --source-timezone. Hours without enough readings are kept as
invalid observations (Validity -1, no value) instead of being dropped, so gaps stay
visible in the graph and break the 24 h episode window exactly like EEA gaps.

python -m src.graph.sensor_community
python -m src.graph ingest data/processed/sensor_community_hourly_eea_format.parquet --revision 1 --source SENSOR_COMMUNITY
"""
import argparse
from pathlib import Path

import pandas as pd

DEFAULT_INPUT = Path('data/processed/sensor_community_hourly_november_2026_complete.csv')
DEFAULT_OUTPUT = Path('data/processed/sensor_community_hourly_eea_format.parquet')
REQUIRED = ['sensor_id', 'hour', 'mean_p2', 'is_valid']


def parse_valid(value):
    text = str(value).strip().lower()
    if text in ('true', '1'):
        return True
    if text in ('false', '0'):
        return False
    raise ValueError('is_valid must be True or False, got ' + repr(value))


def to_eea_rows(hourly, source_file=''):
    missing = [c for c in REQUIRED if c not in hourly.columns]
    if missing:
        raise ValueError('missing columns: ' + ', '.join(missing))
    hours = pd.to_datetime(hourly['hour'])
    if hours.dt.tz is not None:
        raise ValueError('expected naive UTC hours from the Sensor.Community archive')
    start = hours.dt.tz_localize('UTC')
    valid = hourly['is_valid'].map(parse_valid)
    value = pd.to_numeric(hourly['mean_p2'], errors='coerce')
    if (valid & value.isna()).any():
        raise ValueError('a valid hour has no mean_p2 value')
    rows = pd.DataFrame({
        'Samplingpoint': hourly['sensor_id'].astype('int64').astype(str),
        'Pollutant': 6001,
        'Start': start,
        'End': start + pd.Timedelta(hours=1),
        'Value': value.where(valid),
        'Unit': 'ug.m-3',
        'AggType': 'hour',
        'Validity': valid.map({True: 1, False: -1}),
        'Verification': '',
        'ResultTime': '',
        'DataCapture': '',  # EEA's field is a coverage percentage; readings per hour are not comparable
        'FkObservationLog': source_file,
    })
    if rows.duplicated(['Samplingpoint', 'Start']).any():
        raise ValueError('duplicate sensor hour')
    return rows.sort_values(['Start', 'Samplingpoint'], ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=DEFAULT_INPUT)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    rows = to_eea_rows(pd.read_csv(args.input), args.input.name)
    rows.to_parquet(args.output, index=False)
    print(f'{len(rows)} hours, {rows["Samplingpoint"].nunique()} sensors, '
          f'{int((rows["Validity"] == 1).sum())} valid -> {args.output}')


if __name__ == '__main__':
    main()
