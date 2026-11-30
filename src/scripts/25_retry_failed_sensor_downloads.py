
from pathlib import Path
from io import StringIO
import requests
import pandas as pd
import time

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "sensor_community"

COMBINED_FILE = (
    PROCESSED_DIR / "sensor_community_riga_november_2026.csv"
)

FAILURE_FILE = (
    PROCESSED_DIR / "sensor_community_monthly_download_failures.csv"
)

failed_archives = [
    ("2026-11-05", 98755),
    ("2026-11-12", 57947),
    ("2026-11-15", 19119),
    ("2026-11-19", 59265),
]

MAX_ATTEMPTS = 3

session = requests.Session()
session.headers.update({
    "User-Agent": "CleanAirGraph-Research/1.0"
})

new_data = []
remaining_failures = []

print("RETRYING FOUR FAILED ARCHIVES")

for archive_date, sensor_id in failed_archives:

    filename = f"{archive_date}_sds011_sensor_{sensor_id}.csv"
    url = f"https://archive.sensor.community/{archive_date}/{filename}"

    date_folder = RAW_DIR / archive_date
    date_folder.mkdir(parents=True, exist_ok=True)

    raw_file = date_folder / f"sensor_{sensor_id}.csv"

    success = False

    for attempt in range(1, MAX_ATTEMPTS + 1):

        try:
            print(
                f"\n{archive_date} | Sensor {sensor_id} | "
                f"Attempt {attempt}/{MAX_ATTEMPTS}"
            )

            response = session.get(url, timeout=(15, 120))
            response.raise_for_status()

            if not response.content.strip():
                raise ValueError("Downloaded file is empty")

            # Validate CSV before saving it
            df = pd.read_csv(
                StringIO(response.content.decode("utf-8-sig")),
                sep=";"
            )

            if df.empty:
                raise ValueError("CSV contains no records")

            if "P2" not in df.columns:
                raise ValueError("P2 column is missing")

            if "timestamp" not in df.columns:
                raise ValueError("Timestamp column is missing")

            # Add archive information
            df["sensor_id"] = sensor_id
            df["archive_date"] = archive_date

            df["P2"] = pd.to_numeric(
                df["P2"], errors="coerce"
            )

            if "P1" in df.columns:
                df["P1"] = pd.to_numeric(
                    df["P1"], errors="coerce"
                )

            df["timestamp"] = pd.to_datetime(
                df["timestamp"], errors="coerce"
            )

            df = df.dropna(subset=["timestamp", "P2"])

            if df.empty:
                raise ValueError("No valid timestamp/P2 records")

            # Save original archive only after validation
            raw_file.write_bytes(response.content)

            new_data.append(df)
            success = True

            print("SUCCESS:", len(df), "records downloaded")
            break

        except Exception as error:

            print("Download attempt failed:", error)

            if attempt < MAX_ATTEMPTS:
                time.sleep(3 * attempt)

    if not success:
        remaining_failures.append({
            "archive_date": archive_date,
            "sensor_id": sensor_id,
            "error": "All retry attempts failed"
        })

    time.sleep(1)

# Append successful downloads to existing combined dataset
if new_data:

    existing = pd.read_csv(COMBINED_FILE)

    existing["timestamp"] = pd.to_datetime(
        existing["timestamp"], errors="coerce"
    )

    added = pd.concat(new_data, ignore_index=True)

    combined = pd.concat(
        [existing, added],
        ignore_index=True
    )

    before = len(combined)

    # Prevent duplicate sensor/timestamp records
    combined = combined.drop_duplicates(
        subset=["sensor_id", "timestamp"],
        keep="first"
    )

    duplicates_removed = before - len(combined)

    combined.to_csv(COMBINED_FILE, index=False)

    print("\nUPDATED COMBINED DATASET")
    print("New records downloaded:", len(added))
    print("Duplicate records removed:", duplicates_removed)
    print("Total records now:", len(combined))
    print("Unique sensors:", combined["sensor_id"].nunique())

else:
    print("\nNo new archives were successfully downloaded.")

# Update failure log
pd.DataFrame(
    remaining_failures,
    columns=["archive_date", "sensor_id", "error"]
).to_csv(FAILURE_FILE, index=False)

print("\nRETRY SUMMARY")
print("Archives attempted:", len(failed_archives))
print("Successful archives:", len(new_data))
print("Still failing:", len(remaining_failures))
print("Updated failure log:", FAILURE_FILE)
