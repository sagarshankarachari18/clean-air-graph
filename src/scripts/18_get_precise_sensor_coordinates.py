
from pathlib import Path
import requests
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

SENSOR_IDS = [
    19119, 24607, 27269, 40152,
    57947, 59265, 96368, 98755
]

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_coordinates.csv"
)

BASE_URL = "https://data.sensor.community/airrohr/v1/sensor/{}/"

records = []

for sensor_id in SENSOR_IDS:
    print(f"Checking sensor {sensor_id}...")

    response = requests.get(
        BASE_URL.format(sensor_id),
        timeout=30
    )
    response.raise_for_status()

    data = response.json()

    if not data:
        raise ValueError(f"No data for sensor {sensor_id}")

    locations = {}

    for reading in data:
        location = reading.get("location") or {}

        if location.get("latitude") is None:
            continue

        if location.get("longitude") is None:
            continue

        coordinates = (
            float(location["longitude"]),
            float(location["latitude"])
        )

        locations[coordinates] = location

    if len(locations) != 1:
        raise ValueError(
            f"Sensor {sensor_id}: expected one coordinate pair, "
            f"found {len(locations)}"
        )

    (longitude, latitude), location = next(iter(locations.items()))

    exact = location.get("exact_location") == 1

    records.append({
        "sensor_id": sensor_id,
        "longitude": longitude,
        "latitude": latitude,
        "location_accuracy": (
            "exact_location_flag_1"
            if exact else "approximate_exact_location_flag_0"
        ),
        "exact_location": location.get("exact_location"),
        "altitude_m": location.get("altitude"),
        "location_id": location.get("id"),
        "provenance": (
            "Sensor.Community sensor API "
            f"/airrohr/v1/sensor/{sensor_id}/; "
            "retrieved 2026-11-30"
        )
    })

df = pd.DataFrame(records)

df.to_csv(OUTPUT_FILE, index=False)

print("\nCoordinates file created successfully!")
print("Output:", OUTPUT_FILE)
print("Sensors:", len(df))
print(df.to_string(index=False))
