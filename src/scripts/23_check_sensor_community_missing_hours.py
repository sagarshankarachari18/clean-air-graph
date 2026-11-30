
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]

INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_hourly_november_2026.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "sensor_community_missing_hours_audit.csv"
)

df = pd.read_csv(INPUT_FILE)

df["hour"] = pd.to_datetime(df["hour"])

sensor_ids = sorted(df["sensor_id"].unique())

start = pd.Timestamp("2026-11-01 00:00:00")
end = pd.Timestamp("2026-11-29 23:00:00")

all_hours = pd.date_range(start, end, freq="h")

expected = pd.MultiIndex.from_product(
    [sensor_ids, all_hours],
    names=["sensor_id", "hour"]
).to_frame(index=False)

actual = df[["sensor_id", "hour"]].drop_duplicates()

audit = expected.merge(
    actual.assign(record_exists=True),
    on=["sensor_id", "hour"],
    how="left"
)

audit["record_exists"] = (
    audit["record_exists"].fillna(False).astype(bool)
)

audit["hour_status"] = audit["record_exists"].map({
    True: "Hourly record exists",
    False: "Missing hour - invalid"
})

audit.to_csv(OUTPUT_FILE, index=False)

summary = (
    audit.groupby("sensor_id")
    .agg(
        expected_hours=("hour", "count"),
        existing_hours=("record_exists", "sum"),
        missing_hours=("record_exists", lambda x: (~x).sum())
    )
    .reset_index()
)

print("\nMISSING-HOUR AUDIT")
print(summary.to_string(index=False))

print("\nTotal expected hours:", len(audit))
print("Existing hourly records:", int(audit["record_exists"].sum()))
print("Missing hourly records:", int((~audit["record_exists"]).sum()))

print("\nSaved to:", OUTPUT_FILE)
