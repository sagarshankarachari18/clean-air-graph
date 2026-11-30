from pathlib import Path
from io import StringIO
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

RAW_FILE = (
    PROJECT_ROOT / "data" / "raw" / "sensor_community"
    / "2026-11-05" / "sensor_98755.csv"
)

COMBINED_FILE = (
    PROJECT_ROOT / "data" / "processed"
    / "sensor_community_riga_november_2026.csv"
)

FAILURE_FILE = (
    PROJECT_ROOT / "data" / "processed"
    / "sensor_community_monthly_download_failures.csv"
)

# Read the recovered raw archive
new_data = pd.read_csv(RAW_FILE, sep=";")

new_data["sensor_id"] = 98755
new_data["archive_date"] = "2026-11-05"
new_data["timestamp"] = pd.to_datetime(
    new_data["timestamp"], errors="coerce"
)
new_data["P2"] = pd.to_numeric(
    new_data["P2"], errors="coerce"
)

new_data = new_data.dropna(subset=["timestamp", "P2"])

# Load existing combined dataset
existing = pd.read_csv(COMBINED_FILE)
existing["timestamp"] = pd.to_datetime(
    existing["timestamp"], errors="coerce"
)

# Append recovered records
combined = pd.concat(
    [existing, new_data],
    ignore_index=True
)

before = len(combined)

combined = combined.drop_duplicates(
    subset=["sensor_id", "timestamp"],
    keep="first"
)

duplicates_removed = before - len(combined)

combined.to_csv(COMBINED_FILE, index=False)

# Clear the failure log because all four retries succeeded
pd.DataFrame(
    columns=["archive_date", "sensor_id", "error"]
).to_csv(FAILURE_FILE, index=False)

print("\nFINAL ARCHIVE ADDED")
print("Recovered records:", len(new_data))
print("Duplicates removed:", duplicates_removed)
print("Total combined records:", len(combined))
print("Unique sensors:", combined["sensor_id"].nunique())
print("Failure log cleared:", FAILURE_FILE)
