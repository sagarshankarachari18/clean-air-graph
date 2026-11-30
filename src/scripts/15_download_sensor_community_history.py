
import requests
import pandas as pd
from pathlib import Path
from io import StringIO

PROJECT_ROOT = Path(__file__).resolve().parents[2]

PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "sensor_community"

# Read the archive check results
summary_file = PROCESSED_DIR / "sensor_community_history_check.csv"
summary = pd.read_csv(summary_file)

# Use the date already tested in Script 14
archive_date = summary["archive_date"].iloc[0]

date_folder = RAW_DIR / archive_date
date_folder.mkdir(parents=True, exist_ok=True)

all_data = []

print("Downloading Sensor.Community historical data...")
print("Archive date:", archive_date)

for _, row in summary.iterrows():

    sensor_id = str(row["sensor_id"])

    if row["status"] != "Available":
        continue

    url = (
        f"https://archive.sensor.community/{archive_date}/"
        f"{archive_date}_sds011_sensor_{sensor_id}.csv"
    )

    try:
        response = requests.get(url, timeout=60)
        response.raise_for_status()

        # Preserve the original archive
        raw_file = date_folder / f"sensor_{sensor_id}.csv"
        raw_file.write_bytes(response.content)

        # Read archive CSV
        df = pd.read_csv(
            StringIO(response.text),
            sep=";"
        )

        # Add sensor ID if not already present
        if "sensor_id" not in df.columns:
            df["sensor_id"] = sensor_id

        # Convert PM measurements to numeric
        for column in ["P1", "P2"]:
            if column in df.columns:
                df[column] = pd.to_numeric(
                    df[column], errors="coerce"
                )

        all_data.append(df)

        print(
            f"Sensor {sensor_id}: "
            f"{len(df)} records downloaded"
        )

    except Exception as error:
        print(f"Sensor {sensor_id} failed: {error}")

if all_data:
    combined = pd.concat(all_data, ignore_index=True)

    # Save the combined original measurements
    output_file = (
        PROCESSED_DIR /
        f"sensor_community_riga_{archive_date}.csv"
    )

    combined.to_csv(output_file, index=False)

    print("\nDownload completed!")
    print("Total records:", len(combined))
    print("Available columns:", combined.columns.tolist())

    if "P2" in combined.columns:
        print("Records with numeric P2:", combined["P2"].notna().sum())

    if "timestamp" in combined.columns:
        print(
            "First timestamp:",
            combined["timestamp"].min()
        )
        print(
            "Last timestamp:",
            combined["timestamp"].max()
        )

    print("Saved combined data:", output_file)

else:
    print("No archive data downloaded.")
