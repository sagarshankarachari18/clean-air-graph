
import requests
import pandas as pd
import json
from pathlib import Path
from datetime import date, timedelta

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data" / "processed"

json_file = DATA_DIR / "sensor_community_riga_sample.json"

# Test yesterday's archive
archive_date = (date.today() - timedelta(days=1)).isoformat()

with open(json_file, "r", encoding="utf-8") as file:
    data = json.load(file)

# Get unique SDS011 sensor IDs
sensor_ids = set()

for item in data:
    sensor = item.get("sensor", {})
    sensor_type = sensor.get("sensor_type", {}).get("name")

    if sensor_type == "SDS011":
        sensor_id = sensor.get("id")
        if sensor_id is not None:
            sensor_ids.add(str(sensor_id))

print("Archive date:", archive_date)
print("SDS011 sensors found:", sorted(sensor_ids))

results = []

for sensor_id in sorted(sensor_ids):
    url = (
        f"https://archive.sensor.community/{archive_date}/"
        f"{archive_date}_sds011_sensor_{sensor_id}.csv"
    )

    try:
        response = requests.get(url, timeout=30)

        if response.status_code == 200:
            from io import StringIO

            df = pd.read_csv(StringIO(response.text), sep=";")

            p2_count = df["P2"].notna().sum() if "P2" in df else 0

            results.append({
                "sensor_id": sensor_id,
                "archive_date": archive_date,
                "status": "Available",
                "records": len(df),
                "PM2.5_records": p2_count
            })

        elif response.status_code == 404:
            results.append({
                "sensor_id": sensor_id,
                "archive_date": archive_date,
                "status": "No archive file",
                "records": 0,
                "PM2.5_records": 0
            })

        else:
            print("Unexpected response:", sensor_id, response.status_code)

    except requests.RequestException as error:
        print("Error for sensor", sensor_id, error)

summary = pd.DataFrame(results)

print("\nHistorical archive results:")
print(summary.to_string(index=False))

output_file = DATA_DIR / "sensor_community_history_check.csv"
summary.to_csv(output_file, index=False)

print("\nSaved to:", output_file)
