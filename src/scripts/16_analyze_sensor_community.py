
import pandas as pd
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    PROJECT_ROOT / "data" / "processed" /
    "sensor_community_riga_2026-11-29.csv"
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"

df = pd.read_csv(INPUT_FILE)

print("Sensor.Community data quality analysis")
print("=" * 45)

print("\nTotal records:", len(df))
print("Unique sensors:", df["sensor_id"].nunique())

# Convert measurements to numeric
df["P2"] = pd.to_numeric(df["P2"], errors="coerce")

# Check missing values
print("\nMissing values:")
print(df.isnull().sum())

# Check duplicate sensor timestamps
duplicates = df.duplicated(
    subset=["sensor_id", "timestamp"]
).sum()

print("\nDuplicate sensor timestamps:", duplicates)

# PM2.5 statistics
print("\nPM2.5 (P2) statistics:")
print(df["P2"].describe())

# Negative and zero readings
print("\nNegative P2 readings:", (df["P2"] < 0).sum())
print("Zero P2 readings:", (df["P2"] == 0).sum())

# Records per sensor
print("\nRecords per sensor:")
print(df.groupby("sensor_id").size())

# Sensor coordinates
print("\nSensor locations:")
locations = df.groupby("sensor_id")[["lat", "lon"]].first()
print(locations)

# Save audit
audit = {
    "total_records": len(df),
    "unique_sensors": df["sensor_id"].nunique(),
    "missing_p2": df["P2"].isna().sum(),
    "duplicate_sensor_timestamps": duplicates,
    "negative_p2": (df["P2"] < 0).sum(),
    "zero_p2": (df["P2"] == 0).sum()
}

audit_df = pd.DataFrame([audit])

output_file = OUTPUT_DIR / "sensor_community_quality_audit.csv"
audit_df.to_csv(output_file, index=False)

print("\nQuality audit saved to:", output_file)
print("\nAnalysis completed!")
