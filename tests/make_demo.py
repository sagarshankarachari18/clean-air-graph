"""Create synthetic Parquet using the real pipeline's columns."""
from pathlib import Path
import pandas as pd


def rows(sensor='SYNTHETIC/A', hours=48, value=20):
    return [dict(Samplingpoint=sensor, Pollutant=6001, Start=t,
                 End=t+pd.Timedelta(hours=1), Value=value, Unit='ug.m-3',
                 AggType='hour', Validity=1) for t in
            pd.date_range('2025-01-01', periods=hours, freq='h', tz='UTC')]


if __name__ == '__main__':
    target = Path('/tmp/clean-air-synthetic.parquet')
    pd.DataFrame(rows()+rows('SYNTHETIC/B')).to_parquet(target)
    print(target)
