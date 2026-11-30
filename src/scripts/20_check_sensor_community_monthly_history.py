
from pathlib import Path
from datetime import date, timedelta
import requests
import pandas as pd
import time

PROJECT_ROOT = Path(__file__).resolve().parents[2]

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_monthly_availability.csv"
)

SENSOR_IDS = [
    19119, 24607, 27269, 40152,
    57947, 59265, 96368, 98755
]

START_DATE = date(2026, 11, 1)
END_DATE = date(2026, 11, 29)

BASE_URL = "https://archive.sensor.community"

records = []

current_date = START_DATE

print("Checking Sensor.Community historical archives...")
print("Period:", START_DATE, "to", END_DATE)
print("Sensors:", len(SENSOR_IDS))

with requests.Session() as session:

    while current_date <= END_DATE:

        archive_date = current_date.isoformat()

        print(f"\nChecking date: {archive_date}")

        for sensor_id in SENSOR_IDS:

            filename = (
                f"{archive_date}_sds011_sensor_{sensor_id}.csv"
            )

            url = f"{BASE_URL}/{archive_date}/{filename}"

            try:
                response = session.get(
                    url,
                    timeout=30,
                    stream=True
                )

                available = response.status_code == 200
                response.close()

                records.append({
                    "archive_date": archive_date,
                    "sensor_id": sensor_id,
                    "status": (
                        "Available" if available else "Unavailable"
                    ),
                    "http_status": response.status_code
                })

                print(
                    f"Sensor {sensor_id}: "
                    f"{'Available' if available else 'Unavailable'}"
                )

            except requests.RequestException as error:

                records.append({
                    "archive_date": archive_date,
                    "sensor_id": sensor_id,
                    "status": "Request failed",
                    "http_status": None
                })

                print(f"Sensor {sensor_id}: Request failed - {error}")

            time.sleep(0.1)

        current_date += timedelta(days=1)

df = pd.DataFrame(records)

df.to_csv(OUTPUT_FILE, index=False)

print("\nAvailability check completed!")
print("Total checks:", len(df))
print("\nAvailability summary:")
print(df["status"].value_counts().to_string())

print("\nAvailable records by sensor:")
print(
    df[df["status"] == "Available"]
    .groupby("sensor_id")
    .size()
    .to_string()
)

print("\nSaved to:", OUTPUT_FILE)
