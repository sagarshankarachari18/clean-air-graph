
from pathlib import Path
import pandas as pd

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = PROJECT_ROOT / "data" / "raw" / "eea" / "riga_pm25"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Input files
daily_file = DATA_DIR / "SPO-LV0RKR9_06001_100.parquet"
hourly_file = DATA_DIR / "SPO-LV0RKR9_06001_101.parquet"


def clean_pm25_file(file_path, output_file, data_type):
    print(f"\nProcessing {data_type} data...")

    # Read original Parquet file
    df = pd.read_parquet(file_path)

    total_records = len(df)

    # Convert measurement values to numeric
    df["Value"] = pd.to_numeric(df["Value"], errors="coerce")

    # Keep records marked valid by EEA
    valid = df["Validity"].eq(1)

    # Keep records with numeric measurements
    numeric = df["Value"].notna()

    # Exclude negative measurements from analysis
    non_negative = df["Value"] >= 0

    # Apply all cleaning conditions
    clean_df = df[valid & numeric & non_negative].copy()

    # Save cleaned CSV
    clean_df.to_csv(output_file, index=False)

    # Report results
    kept_records = len(clean_df)
    excluded_records = total_records - kept_records

    print(f"Total records: {total_records}")
    print(f"Clean records: {kept_records}")
    print(f"Excluded records: {excluded_records}")
    print(f"Saved to: {output_file}")

    return {
        "data_type": data_type,
        "total_records": total_records,
        "clean_records": kept_records,
        "excluded_records": excluded_records
    }


# Clean daily data
daily_result = clean_pm25_file(
    daily_file,
    OUTPUT_DIR / "riga_pm25_daily_clean.csv",
    "Daily"
)

# Clean hourly data
hourly_result = clean_pm25_file(
    hourly_file,
    OUTPUT_DIR / "riga_pm25_hourly_clean.csv",
    "Hourly"
)

# Save a cleaning summary
summary = pd.DataFrame([daily_result, hourly_result])

summary.to_csv(
    OUTPUT_DIR / "riga_pm25_cleaning_summary.csv",
    index=False
)

print("\nCleaning completed successfully!")
print(summary.to_string(index=False))
