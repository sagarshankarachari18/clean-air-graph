
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    PROJECT_ROOT / "data" / "processed"
    / "sensor_community_riga_november_2026.csv"
)

df = pd.read_csv(INPUT_FILE)

df["timestamp"] = pd.to_datetime(
    df["timestamp"], errors="coerce"
)

df["P2"] = pd.to_numeric(df["P2"], errors="coerce")

sensor = df[df["sensor_id"] == 59265].copy()
sensor = sensor.dropna(subset=["timestamp", "P2"])
sensor = sensor.sort_values("timestamp")

print("\nSENSOR 59265 INVESTIGATION")
print("Total measurements:", len(sensor))
print("First timestamp:", sensor["timestamp"].min())
print("Last timestamp:", sensor["timestamp"].max())

# Measurements per day
sensor["date"] = sensor["timestamp"].dt.date

print("\nMEASUREMENTS PER DAY")
print(sensor.groupby("date").size().to_string())

# Measurements per hour
sensor["hour"] = sensor["timestamp"].dt.floor("h")

hourly_counts = sensor.groupby("hour").size()

print("\nREADINGS PER HOUR")
print(hourly_counts.describe())

print("\nHOURS WITH MORE THAN 60 READINGS")
print(hourly_counts[hourly_counts > 60].head(20))

# Time interval between consecutive readings
intervals = (
    sensor["timestamp"]
    .diff()
    .dt.total_seconds()
    .dropna()
)

print("\nTIME BETWEEN CONSECUTIVE READINGS (SECONDS)")
print(intervals.describe())

print("\nMOST COMMON INTERVALS (SECONDS)")
print(intervals.round().value_counts().head(15))

# Duplicate timestamps
duplicates = sensor.duplicated(
    subset=["timestamp"], keep=False
)

print("\nDUPLICATE TIMESTAMP ROWS:", int(duplicates.sum()))

print("\nP2 VALUE STATISTICS")
print(sensor["P2"].describe())

print("\nINVESTIGATION COMPLETE")
