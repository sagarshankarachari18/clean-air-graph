
import requests
import pandas as pd
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Approximate bounding box around Riga
url = (
    "https://data.sensor.community/airrohr/v1/filter/"
    "box=56.85,23.90,57.10,24.30"
)

headers = {
    "User-Agent": "CleanAirGraph-StudentResearch/1.0"
}

print("Checking Sensor.Community sensors around Riga...")

try:
    response = requests.get(
        url,
        headers=headers,
        timeout=60
    )
    response.raise_for_status()

    data = response.json()

    print("Total sensor records:", len(data))

    # Save original API response
    json_file = OUTPUT_DIR / "sensor_community_riga_sample.json"

    with open(json_file, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)

    records = []

    for item in data:
        location = item.get("location", {})
        sensor = item.get("sensor", {})

        for measurement in item.get("sensordatavalues", []):
            records.append({
                "sensor_id": sensor.get("id"),
                "sensor_type": sensor.get("sensor_type", {}).get("name"),
                "latitude": location.get("latitude"),
                "longitude": location.get("longitude"),
                "timestamp": item.get("timestamp"),
                "value_type": measurement.get("value_type"),
                "value": measurement.get("value")
            })

    df = pd.DataFrame(records)

    if df.empty:
        print("No measurements found in the Riga bounding box.")
    else:
        print("\nAvailable measurement types:")
        print(df["value_type"].value_counts().to_string())

        print("\nAvailable sensor types:")
        print(df["sensor_type"].value_counts().to_string())

        # Look for particulate matter measurements
        pm_data = df[
            df["value_type"].str.contains(
                "P1|P2|PM2.5|PM10",
                case=False,
                na=False
            )
        ].copy()

        csv_file = OUTPUT_DIR / "sensor_community_riga_sample.csv"
        pm_data.to_csv(csv_file, index=False)

        print("\nParticulate matter measurement records:", len(pm_data))
        print("Saved JSON:", json_file)
        print("Saved PM sample CSV:", csv_file)

        print("\nSample PM measurements:")
        print(pm_data.head(10).to_string(index=False))

except requests.RequestException as error:
    print("Download failed:", error)

except ValueError as error:
    print("Could not read API response:", error)
