
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_riga_november_2026.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_hourly_november_2026.csv"
)

SUMMARY_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_hourly_quality_summary.csv"
)

# Proposed rule: at least 6 readings in an hour
MIN_READINGS_PER_HOUR = 6

print("Loading historical Sensor.Community data...")

df = pd.read_csv(INPUT_FILE)

# Check required columns
required_columns = ["sensor_id", "timestamp", "P2"]

missing_columns = [
    column for column in required_columns
    if column not in df.columns
]

if missing_columns:
    raise ValueError(
        f"Missing required columns: {missing_columns}"
    )

# Convert timestamp and P2 to appropriate types
df["timestamp"] = pd.to_datetime(
    df["timestamp"],
    errors="coerce"
)

df["P2"] = pd.to_numeric(
    df["P2"],
    errors="coerce"
)

# Remove rows without essential information
initial_records = len(df)

df = df.dropna(
    subset=["sensor_id", "timestamp", "P2"]
).copy()

# Remove duplicate sensor readings at the same timestamp
before_duplicates = len(df)

df = df.drop_duplicates(
    subset=["sensor_id", "timestamp"],
    keep="first"
)

duplicates_removed = before_duplicates - len(df)

# Create the hourly timestamp
df["hour"] = df["timestamp"].dt.floor("h")

print("Original records:", initial_records)
print("Records after removing missing values:", len(df))
print("Duplicate readings removed:", duplicates_removed)

# Calculate hourly averages separately for each sensor
hourly = (
    df.groupby(["sensor_id", "hour"])
    .agg(
        mean_p2=("P2", "mean"),
        reading_count=("P2", "count"),
        minimum_p2=("P2", "min"),
        maximum_p2=("P2", "max")
    )
    .reset_index()
)

# Apply the minimum-reading rule
hourly["is_valid"] = (
    hourly["reading_count"] >= MIN_READINGS_PER_HOUR
)

hourly["validity_reason"] = hourly["is_valid"].map(
    {
        True: "Sufficient readings",
        False: "Fewer than 6 readings"
    }
)

# Keep the threshold visible in the output
hourly["minimum_required_readings"] = (
    MIN_READINGS_PER_HOUR
)

# Round averages for readability, retaining adequate precision
hourly["mean_p2"] = hourly["mean_p2"].round(3)

# Sort output
hourly = hourly.sort_values(
    ["sensor_id", "hour"]
)

# Save hourly dataset
hourly.to_csv(OUTPUT_FILE, index=False)

# Create quality summary for each sensor
summary = (
    hourly.groupby("sensor_id")
    .agg(
        total_hours=("hour", "count"),
        valid_hours=("is_valid", "sum"),
        invalid_hours=("is_valid", lambda x: (~x).sum()),
        average_readings_per_hour=("reading_count", "mean"),
        total_readings=("reading_count", "sum")
    )
    .reset_index()
)

summary["valid_percentage"] = (
    summary["valid_hours"]
    / summary["total_hours"]
    * 100
).round(2)

summary.to_csv(SUMMARY_FILE, index=False)

# Display results
print("\nHOURLY PROCESSING COMPLETED")

print("Total hourly records:", len(hourly))
print("Valid hours:", int(hourly["is_valid"].sum()))
print("Invalid hours:", int((~hourly["is_valid"]).sum()))

print("\nHourly data by sensor:")
print(summary.to_string(index=False))

print("\nHourly dataset saved to:")
print(OUTPUT_FILE)

print("\nQuality summary saved to:")
print(SUMMARY_FILE)

print("\nFirst 10 hourly records:")
print(hourly.head(10).to_string(index=False))
