
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_riga_sample.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_coordinates.csv"
)

df = pd.read_csv(INPUT_FILE)

coordinates = (
    df[["sensor_id", "longitude", "latitude"]]
    .drop_duplicates(subset="sensor_id")
    .sort_values("sensor_id")
    .copy()
)

coordinates["provenance"] = (
    "Sensor.Community Riga API sample, "
    "2026-11-30; coordinates as returned by API"
)

coordinates = coordinates[
    ["sensor_id", "longitude", "latitude", "provenance"]
]

coordinates.to_csv(OUTPUT_FILE, index=False)

print("Sensor coordinates file created!")
print("Output:", OUTPUT_FILE)
print("Unique sensors:", len(coordinates))
print(coordinates.to_string(index=False))
