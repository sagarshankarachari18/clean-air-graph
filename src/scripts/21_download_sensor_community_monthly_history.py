
from pathlib import Path
from io import StringIO
import requests
import pandas as pd
import time

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "sensor_community"

AVAILABILITY_FILE = (
    PROCESSED_DIR / "sensor_community_monthly_availability.csv"
)

OUTPUT_FILE = (
    PROCESSED_DIR / "sensor_community_riga_november_2026.csv"
)

FAILURE_FILE = (
    PROCESSED_DIR / "sensor_community_monthly_download_failures.csv"
)

availability = pd.read_csv(AVAILABILITY_FILE)
available = availability[availability["status"] == "Available"]

all_data = []
failures = []

session = requests.Session()

print("Downloading available Sensor.Community archives...")
print("Archives to download:", len(available))

for _, row in available.iterrows():

    archive_date = row["archive_date"]
    sensor_id = int(row["sensor_id"])

    filename = f"{archive_date}_sds011_sensor_{sensor_id}.csv"

    url = f"https://archive.sensor.community/{archive_date}/{filename}"

    date_folder = RAW_DIR / archive_date
    date_folder.mkdir(parents=True, exist_ok=True)

    raw_file = date_folder / f"sensor_{sensor_id}.csv"

    try:
        response = session.get(url, timeout=60)
        response.raise_for_status()

        if not response.content.strip():
            raise ValueError("Downloaded file is empty")

        # Preserve the original archive file
        raw_file.write_bytes(response.content)

        # Read the original semicolon-separated CSV
        df = pd.read_csv(
            StringIO(response.content.decode("utf-8-sig")),
            sep=";"
        )

        if df.empty:
            raise ValueError("CSV contains no records")

        if "P2" not in df.columns:
            raise ValueError("P2 column is missing")

        # Attach archive information
        df["sensor_id"] = sensor_id
        df["archive_date"] = archive_date

        df["P2"] = pd.to_numeric(df["P2"], errors="coerce")

        if "P1" in df.columns:
            df["P1"] = pd.to_numeric(df["P1"], errors="coerce")

        all_data.append(df)

        print(
            f"{archive_date} | Sensor {sensor_id} | "
            f"{len(df)} records"
        )

    except Exception as error:

        failures.append({
            "archive_date": archive_date,
            "sensor_id": sensor_id,
            "error": str(error)
        })

        print(
            f"FAILED: {archive_date} | "
            f"Sensor {sensor_id} | {error}"
        )

    time.sleep(0.1)

# Save combined data
if all_data:

    combined = pd.concat(all_data, ignore_index=True)

    if "timestamp" in combined.columns:
        combined["timestamp"] = pd.to_datetime(
            combined["timestamp"],
            errors="coerce"
        )

    combined.to_csv(OUTPUT_FILE, index=False)

    print("\nDOWNLOAD SUMMARY")
    print("Successful archive files:", len(all_data))
    print("Failed archive files:", len(failures))
    print("Total measurement records:", len(combined))
    print("Numeric P2 records:", combined["P2"].notna().sum())
    print("Unique sensors:", combined["sensor_id"].nunique())

    if "timestamp" in combined.columns:
        print("First timestamp:", combined["timestamp"].min())
        print("Last timestamp:", combined["timestamp"].max())

    print("Combined file:", OUTPUT_FILE)

else:
    print("No data was downloaded.")

# Save failures for audit
pd.DataFrame(
    failures,
    columns=["archive_date", "sensor_id", "error"]
).to_csv(FAILURE_FILE, index=False)

print("Failure log:", FAILURE_FILE)
