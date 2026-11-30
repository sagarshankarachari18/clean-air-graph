
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

HOURLY_FILE = (
    PROJECT_ROOT / "data" / "processed"
    / "sensor_community_hourly_november_2026.csv"
)

COORDINATES_FILE = (
    PROJECT_ROOT / "data" / "processed"
    / "sensor_coordinates.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT / "data" / "processed"
    / "sensor_community_hourly_november_2026_complete.csv"
)

# Load data
hourly = pd.read_csv(HOURLY_FILE)
coordinates = pd.read_csv(COORDINATES_FILE)

hourly["hour"] = pd.to_datetime(hourly["hour"])

# Get all eight sensor IDs
sensor_ids = sorted(coordinates["sensor_id"].unique())

# Create all 696 hours for November 1–29
all_hours = pd.date_range(
    start="2026-11-01 00:00:00",
    end="2026-11-29 23:00:00",
    freq="h"
)

# Create every expected sensor-hour combination
expected = pd.MultiIndex.from_product(
    [sensor_ids, all_hours],
    names=["sensor_id", "hour"]
).to_frame(index=False)

# Match existing measurements
complete = expected.merge(
    hourly,
    on=["sensor_id", "hour"],
    how="left",
    indicator=True
)

# Identify missing hours
missing = complete["_merge"] == "left_only"

# Mark missing hours as invalid
complete.loc[missing, "reading_count"] = 0
complete.loc[missing, "is_valid"] = False
complete.loc[missing, "validity_reason"] = "No readings"

# Remove temporary column
complete = complete.drop(columns=["_merge"])

# Save complete dataset
complete.to_csv(OUTPUT_FILE, index=False)

print("\nCOMPLETE HOURLY DATASET")
print("Sensors:", len(sensor_ids))
print("Hours per sensor:", len(all_hours))
print("Total expected sensor-hours:", len(complete))
print("Missing hours added:", int(missing.sum()))
print("Existing hourly records:", int((~missing).sum()))

print("\nMissing hours by sensor:")
print(
    complete[complete["validity_reason"] == "No readings"]
    .groupby("sensor_id")
    .size()
)

print("\nSaved to:", OUTPUT_FILE)
