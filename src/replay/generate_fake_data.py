"""Generate synthetic hourly PM2.5 data for Riga in the EEA Parquet format.

The files have the same columns as the real EEA downloads, so the same replay and
ingestion code reads both. Sensor ids become "EEA:SYNTHETIC/<district>" in Neo4j.

Output in data/sample/:
    synthetic_rev1.parquet  all observations (revision 1 snapshot)
    synthetic_rev2.parquet  a few corrected observations (revision 2 snapshot)
    sensors.csv             sensor_id, name, lat, lon, district_id, source
    mappings.csv            sensor -> district, for `python -m src.graph geography`

Run from the project root: python -m src.replay.generate_fake_data
"""

from pathlib import Path

import numpy as np
import pandas as pd

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "data" / "sample"
SEED = 42  # fixed seed: everyone gets exactly the same data
START = pd.Timestamp("2026-10-01 00:00", tz="UTC")
DAYS = 30
MISSING_SHARE = 0.01  # about 1% of normal hours are missing
INVALID_SHARE = 0.005  # about 0.5% of normal hours are marked invalid (-999)
CORRECTION_COUNT = 20  # observations that get a corrected value in revision 2

# (district slug, name, lat, lon). Each point lies inside the real district boundary
# (representative point of data/raw/geography/apkaimes.gpkg).
SENSORS = [
    ("centrs", "Centrs", 56.9584, 24.1193),
    ("avoti", "Avoti", 56.9522, 24.1446),
    ("grizinkalns", "Grīziņkalns", 56.9612, 24.1488),
    ("teika", "Teika", 56.9758, 24.1749),
    ("purvciems", "Purvciems", 56.9562, 24.1834),
    ("mezciems", "Mežciems", 56.9673, 24.2247),
    ("sarkandaugava", "Sarkandaugava", 57.0005, 24.1222),
    ("mezaparks", "Mežaparks", 57.0037, 24.1568),
    ("imanta", "Imanta", 56.9620, 24.0160),
    ("agenskalns", "Āgenskalns", 56.9386, 24.0717),  # clean control: no episodes
]

# (start, hours, peak µg/m3, districts in spreading order; each next one starts 2 h later)
# Consecutive districts in each list are real neighbours.
EPISODES = [
    ("2026-10-03 06:00", 40, 32, ["centrs", "avoti", "grizinkalns"]),
    ("2026-10-10 18:00", 36, 26, ["teika", "purvciems", "mezciems"]),
    ("2026-10-16 00:00", 60, 45, ["grizinkalns", "centrs", "teika", "purvciems"]),
    ("2026-10-22 12:00", 30, 24, ["sarkandaugava", "mezaparks"]),
    ("2026-10-26 08:00", 30, 28, ["imanta"]),  # isolated episode, no neighbour affected
]
SPREAD_HOURS = 2

# A 3-hour gap inside an episode: the episode rule needs 24 consecutive hours,
# so this splits Teika's episode in two. Useful for testing.
GAP_IN_EPISODE = ("teika", "2026-10-17 06:00", 3)
# A longer outage on the clean sensor
OUTAGE = ("agenskalns", "2026-10-20 03:00", 18)


def sampling_point(district):
    return f"SYNTHETIC/{district}"


def sensor_id(district):
    # src.graph.model.normalize builds sensor ids as "EEA:" + Samplingpoint
    return "EEA:" + sampling_point(district)


def episode_windows(district):
    """(first hour, hours, peak) of every episode that affects this district."""
    windows = []
    for start, length, peak, districts in EPISODES:
        if district in districts:
            first = pd.Timestamp(start, tz="UTC") + pd.Timedelta(hours=SPREAD_HOURS * districts.index(district))
            windows.append((first, length, peak))
    return windows


def near_episode(times, district):
    """True for hours within 24 h of an episode, where the 24 h mean could change."""
    near = np.zeros(len(times), dtype=bool)
    for first, length, _ in episode_windows(district):
        last = first + pd.Timedelta(hours=length)
        near |= (times >= first - pd.Timedelta(hours=24)) & (times < last + pd.Timedelta(hours=24))
    return near


def hourly_values(hours, district, rng):
    """Normal air below 13 µg/m3 with traffic peaks, plus the episodes."""
    hour_of_day = hours.hour.to_numpy()
    traffic = 1.5 * np.exp(-((hour_of_day - 8) ** 2) / 8) + 2.0 * np.exp(-((hour_of_day - 18) ** 2) / 10)
    values = np.clip(rng.uniform(5, 8) + traffic + rng.normal(0, 1.2, len(hours)), 2, 13)

    for first, length, peak in episode_windows(district):
        position = hours.get_loc(first)
        for i in range(length):
            # Trapezoid: 4 hours up, plateau, 4 hours down
            shape = min(1.0, (i + 1) / 4, (length - i) / 4)
            values[position + i] = max(values[position + i], 12 + (peak - 12) * shape + rng.uniform(-1.5, 1.5))
    return values


def build_sensors():
    return pd.DataFrame(
        [
            {
                "sensor_id": sensor_id(district),
                "name": f"Synthetic sensor {name}",
                "lat": lat,
                "lon": lon,
                "district_id": f"GEO_RIGA:{district}",
                "source": "synthetic",
            }
            for district, name, lat, lon in SENSORS
        ]
    )


def build_observations(rng):
    hours = pd.date_range(START, periods=DAYS * 24, freq="h")
    frames = []

    for district, *_ in SENSORS:
        frame = pd.DataFrame({"Start": hours, "Value": hourly_values(hours, district, rng).round(1)})
        frame["Samplingpoint"] = sampling_point(district)
        frame["Validity"] = 1
        normal = ~near_episode(frame["Start"], district)

        # Missing and invalid hours, only away from episodes so the expected episodes stay clear
        missing = normal & (rng.random(len(frame)) < MISSING_SHARE)
        invalid = normal & ~missing & (rng.random(len(frame)) < INVALID_SHARE)
        frame.loc[invalid, ["Value", "Validity"]] = [-999.0, -1]

        for gap_district, gap_start, gap_hours in (GAP_IN_EPISODE, OUTAGE):
            if district == gap_district:
                gap_from = pd.Timestamp(gap_start, tz="UTC")
                missing |= (frame["Start"] >= gap_from) & (frame["Start"] < gap_from + pd.Timedelta(hours=gap_hours))

        frames.append(frame[~missing])

    data = pd.concat(frames, ignore_index=True)
    data["End"] = data["Start"] + pd.Timedelta(hours=1)
    data["Pollutant"] = 6001
    data["Unit"] = "ug.m-3"
    data["AggType"] = "hour"
    data["Verification"] = 1
    data["ResultTime"] = pd.Timestamp("2026-11-01 00:00", tz="UTC")
    data["DataCapture"] = None
    data["FkObservationLog"] = "synthetic"
    columns = ["Samplingpoint", "Pollutant", "Start", "End", "Value", "Unit", "AggType",
               "Validity", "Verification", "ResultTime", "DataCapture", "FkObservationLog"]
    return data.sort_values(["Start", "Samplingpoint"], ignore_index=True)[columns]


def build_corrections(data, rng):
    """Revision 2 snapshot: a few valid normal hours with a slightly different value.

    Corrections are away from episodes and change the value by at most 1.5,
    so they never create or remove an episode.
    """
    candidates = data[data["Validity"] == 1]
    candidates = candidates[[
        not near_episode(pd.DatetimeIndex([row.Start]), row.Samplingpoint.split("/")[1])[0]
        for row in candidates.itertuples()
    ]]
    chosen = rng.choice(candidates.index, size=CORRECTION_COUNT, replace=False)
    corrections = data.loc[np.sort(chosen)].copy()
    change = rng.uniform(0.5, 1.5, CORRECTION_COUNT) * rng.choice([-1, 1], CORRECTION_COUNT)
    corrections["Value"] = (corrections["Value"] + change).round(1)
    corrections["ResultTime"] = pd.Timestamp("2026-11-15 00:00", tz="UTC")
    return corrections


def main():
    rng = np.random.default_rng(SEED)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    sensors = build_sensors()
    observations = build_observations(rng)
    corrections = build_corrections(observations, rng)
    mappings = sensors[["sensor_id", "district_id"]].assign(provenance="synthetic demo sensor")

    observations.to_parquet(OUTPUT_DIR / "synthetic_rev1.parquet", index=False)
    corrections.to_parquet(OUTPUT_DIR / "synthetic_rev2.parquet", index=False)
    sensors.to_csv(OUTPUT_DIR / "sensors.csv", index=False, lineterminator="\n")
    mappings.to_csv(OUTPUT_DIR / "mappings.csv", index=False, lineterminator="\n")

    print(f"Saved {len(sensors)} sensors, {len(observations)} observations "
          f"and {len(corrections)} corrections to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
