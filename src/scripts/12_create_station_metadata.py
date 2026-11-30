
from pathlib import Path
import pandas as pd

# Find the project root
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Output folder
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Riga monitoring station information
station = {
    "sampling_point_id": "SPO-LV0RKR9_06001_101",
    "station_code": "LV0RKR9",
    "station_name": "Kronvalda bulvaris",
    "latitude": 56.954722,
    "longitude": 24.104722,
    "station_type": "Urban background",
    "location": "Central Riga, park",
    "coordinate_original": "56°57'17 N, 24°06'17 E",
    "coordinate_source": "LVGMC official air quality assessment report"
}

# Create DataFrame
df = pd.DataFrame([station])

# Save CSV
output_file = OUTPUT_DIR / "riga_pm25_station_metadata.csv"
df.to_csv(output_file, index=False)

print("Station metadata created successfully!")
print(df.to_string(index=False))
print(f"\nSaved to: {output_file}")
