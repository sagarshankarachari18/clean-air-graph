"""Clean Air Graph dashboard: PM2.5 pollution episodes in Riga districts.

Shows which districts have an active episode at a chosen hour, connected groups of
neighbouring polluted districts, PM2.5 values per sensor and episode overlaps.
With "Follow replay" it refreshes every few seconds while src/replay/replay.py runs.

Run from the project root: streamlit run dashboard/app.py
"""

import os
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import folium
import geopandas as gpd
import pandas as pd
import streamlit as st
from branca.element import MacroElement
from jinja2 import Template
from neo4j import GraphDatabase
from streamlit_folium import st_folium

ROOT = Path(__file__).resolve().parents[1]
CYPHER = ROOT / "cypher"
BOUNDARIES = ROOT / "data" / "raw" / "geography" / "apkaimes.gpkg"
SENSOR_COORDINATES = ROOT / "data" / "sample" / "sensors.csv"
THRESHOLD = 15  # µg/m3, same as the episode rule
CHART_DAYS = 3  # days shown before and after the selected hour

# Map colours: district fill per status, and sensor dots
COLOURS = {
    "active episode": "#d7301f",
    "no episode": "#d9d9d9",
    "no sensor": "#ffffff",
    "sensor above 15": "#7f0000",
    "sensor below 15": "#ffffff",
}

# Queries that only the dashboard needs. The analysis queries come from cypher/.
SENSORS_QUERY = """
MATCH (s:Sensor)-[:LOCATED_IN]->(d:District)
RETURN s.id AS sensor_id, d.id AS district_id, d.name AS district
ORDER BY district
"""
TIME_RANGE_QUERY = """
MATCH (:District)<-[:LOCATED_IN]-(:Sensor)-[:OBSERVED]->(o:Observation)
WHERE o.agg = 'hour'
RETURN min(o.start) AS first, max(o.start) AS last
"""
VALUES_AT_QUERY = """
MATCH (s:Sensor)-[:LOCATED_IN]->(:District), (s)-[:OBSERVED]->(o:Observation)
WHERE o.agg = 'hour' AND o.start = datetime($at)
RETURN s.id AS sensor_id, o.value AS value, o.valid AS valid
"""
SERIES_QUERY = """
MATCH (:Sensor {id: $sensor})-[:OBSERVED]->(o:Observation)
WHERE o.agg = 'hour' AND o.valid AND o.start >= datetime($from) AND o.start < datetime($to)
RETURN o.start AS time, o.value AS value
ORDER BY time
"""
EPISODES_QUERY = """
MATCH (e:Episode)-[:IN_DISTRICT]->(d:District)
WHERE e.start < datetime($to) AND e.end > datetime($from)
RETURN d.name AS district, e.start AS start, e.end AS end,
       duration.inSeconds(e.start, e.end).seconds / 3600 AS hours
ORDER BY start, district
"""
# The hour with the most districts in an episode. The count can only grow when an
# episode starts, so it is enough to check the start times.
BUSIEST_HOUR_QUERY = """
MATCH (e:Episode)-[:IN_DISTRICT]->(:District)
WITH DISTINCT e.start AS t
MATCH (x:Episode)-[:IN_DISTRICT]->(d:District)
WHERE x.start <= t AND t < x.end
RETURN t AS at, count(DISTINCT d) AS districts
ORDER BY districts DESC, at
LIMIT 1
"""


# ---------- Data access ----------

@st.cache_resource
def get_driver():
    try:
        from dotenv import load_dotenv  # optional: read .env if python-dotenv is installed
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    return GraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
    )


def to_python(value):
    """Neo4j date/time values -> Python datetime, other values unchanged."""
    return value.to_native() if hasattr(value, "to_native") else value


def query(cypher, **params):
    records, _, _ = get_driver().execute_query(cypher, params, database_=os.getenv("NEO4J_DATABASE", "neo4j"))
    return pd.DataFrame([{k: to_python(v) for k, v in r.data().items()} for r in records])


def cypher_file(name, **params):
    return query((CYPHER / f"{name}.cypher").read_text(encoding="utf-8"), **params)


@st.cache_data
def load_districts():
    districts = gpd.read_file(BOUNDARIES).to_crs(4326)
    districts["district_id"] = "GEO_RIGA:" + districts["saite"].str.rstrip("/").str.split("/").str[-1]
    return districts[["district_id", "apkaime", "geometry"]].rename(columns={"apkaime": "name"})


def load_sensors():
    sensors = query(SENSORS_QUERY)
    if not sensors.empty and SENSOR_COORDINATES.exists():
        coordinates = pd.read_csv(SENSOR_COORDINATES)[["sensor_id", "name", "lat", "lon"]]
        sensors = sensors.merge(coordinates, on="sensor_id", how="left")
    return sensors


def iso(moment):
    return moment.astimezone(timezone.utc).isoformat()


# ---------- Page parts ----------

class MapLegend(MacroElement):
    """A small legend box in the bottom-left corner of the map (a Leaflet control)."""

    _template = Template("""
        {% macro script(this, kwargs) %}
        var legend = L.control({position: "bottomleft"});
        legend.onAdd = function () {
            var div = L.DomUtil.create("div");
            div.style.cssText = "background: white; padding: 8px 10px; border-radius: 4px; "
                + "box-shadow: 0 1px 4px rgba(0,0,0,0.4); font: 13px sans-serif; line-height: 22px;";
            div.innerHTML = {{ this.html | tojson }};
            return div;
        };
        legend.addTo({{ this._parent.get_name() }});
        {% endmacro %}
    """)

    def __init__(self):
        super().__init__()
        square = '<span style="display:inline-block;width:14px;height:14px;margin-right:6px;' \
                 'vertical-align:middle;border:1px solid #444;background:{}"></span>{}'
        dot = '<span style="display:inline-block;width:12px;height:12px;margin:0 7px 0 1px;' \
              'vertical-align:middle;border:2px solid #222;border-radius:50%;background:{}"></span>{}'
        self.html = "<br>".join([
            square.format(COLOURS["active episode"], "Active episode"),
            square.format(COLOURS["no episode"], "No episode"),
            square.format(COLOURS["no sensor"], "No sensor"),
            dot.format(COLOURS["sensor above 15"], f"Sensor above {THRESHOLD} µg/m³"),
            dot.format(COLOURS["sensor below 15"], f"Sensor at or below {THRESHOLD}"),
        ])


def district_status(district_id, active_ids, districts_with_sensor):
    if district_id in active_ids:
        return "active episode"
    return "no episode" if district_id in districts_with_sensor else "no sensor"


def district_map(districts, active_ids, sensors, values):
    m = folium.Map(location=[56.95, 24.11], zoom_start=11, tiles=None)
    # Faded background map, so the district colours stand out
    folium.TileLayer("OpenStreetMap", opacity=0.35).add_to(m)

    with_sensor = set(sensors["district_id"])
    shown = districts.assign(status=districts["district_id"].map(
        lambda d: district_status(d, active_ids, with_sensor)))

    folium.GeoJson(
        shown,
        style_function=lambda f: {
            "fillColor": COLOURS[f["properties"]["status"]],
            "fillOpacity": 0.15 if f["properties"]["status"] == "no sensor" else 0.75,
            "color": "#333333", "weight": 1.2,
        },
        tooltip=folium.GeoJsonTooltip(fields=["name", "status"], aliases=["District", "Status"]),
    ).add_to(m)

    if "lat" in sensors:
        readings = sensors.merge(values, on="sensor_id", how="left") if not values.empty else sensors.assign(value=None, valid=None)
        for s in readings.dropna(subset=["lat", "lon"]).itertuples():
            has_value = pd.notna(s.value) and s.valid
            text = f"{s.value:.1f} µg/m³" if has_value else "no valid value"
            above = has_value and s.value > THRESHOLD
            folium.CircleMarker(
                [s.lat, s.lon], radius=7, weight=2, color="#222222", fill=True, fill_opacity=1,
                fill_color=COLOURS["sensor above 15" if above else "sensor below 15"],
                tooltip=f"{s.district}: {text}",
            ).add_to(m)

    MapLegend().add_to(m)
    return m


def show(at, sensors, districts):
    """Everything that depends on the selected hour."""
    active = cypher_file("active", at=iso(at))
    active_ids = set(active["district"]) if not active.empty else set()
    values = query(VALUES_AT_QUERY, at=iso(at))
    window = {"from": iso(at - timedelta(days=CHART_DAYS)), "to": iso(at + timedelta(days=CHART_DAYS))}

    left, middle, right = st.columns(3)
    left.metric("Data time (UTC)", at.strftime("%Y-%m-%d %H:%M"))
    middle.metric("Districts with an active episode", len(active_ids))
    above = values[values["valid"] & (values["value"] > THRESHOLD)] if not values.empty else values
    right.metric(f"Sensors above {THRESHOLD} µg/m³", f"{len(above)} of {len(sensors)}")

    st.subheader("Districts")
    st.caption("An episode is active when the 24 h mean PM2.5 is above 15 µg/m³. Hover over a district or sensor for details.")
    st_folium(district_map(districts, active_ids, sensors, values), height=480,
              use_container_width=True, returned_objects=[], key="map")

    groups = cypher_file("groups", at=iso(at))
    if not groups.empty:
        names = dict(zip(districts["district_id"], districts["name"]))
        st.markdown("**Connected groups of neighbouring polluted districts**")
        for districts_in_group in groups["districts"]:
            st.write(" · ".join(sorted(names.get(d, d) for d in districts_in_group)))

    st.subheader("PM2.5 per sensor")
    sensor = st.selectbox("Sensor", sensors["sensor_id"], format_func=lambda s: sensors.set_index("sensor_id").loc[s, "district"])
    series = query(SERIES_QUERY, sensor=sensor, **window)
    if series.empty:
        st.info("No valid values for this sensor around the selected time.")
    else:
        chart = series.set_index("time").assign(threshold=THRESHOLD)
        st.line_chart(chart, y=["value", "threshold"], y_label="µg/m³", color=["#1f77b4", "#d7301f"])

    st.subheader(f"Episodes within {CHART_DAYS} days of the selected time")
    episodes = query(EPISODES_QUERY, **window)
    if episodes.empty:
        st.write("No episodes.")
    else:
        st.dataframe(episodes, hide_index=True, width="stretch")

    st.subheader("Overlapping episodes in neighbouring districts")
    overlaps = cypher_file("overlaps", **window)
    if overlaps.empty:
        st.write("No overlaps.")
    else:
        names = dict(zip(districts["district_id"], districts["name"]))
        overlaps["district_a"] = overlaps["district_a"].map(names)
        overlaps["district_b"] = overlaps["district_b"].map(names)
        overlaps["hours"] = overlaps["seconds"] // 3600
        st.dataframe(overlaps[["district_a", "district_b", "start", "end", "hours"]].drop_duplicates(),
                     hide_index=True, width="stretch")


# ---------- Main ----------

def main():
    st.set_page_config(page_title="Clean Air Graph", layout="wide")
    st.title("Clean Air Graph: PM2.5 episodes in Riga")

    try:
        get_driver().verify_connectivity()
    except Exception as error:  # show a clear message instead of a stack trace
        st.error(f"Cannot connect to Neo4j: {error}. Start it with `docker compose up -d --wait`.")
        st.stop()

    sensors = load_sensors()
    if sensors.empty:
        st.warning("No sensor is linked to a district yet. Load the synthetic demo (see README, Role 3) "
                   "or real data with verified district mappings.")
        st.stop()
    districts = load_districts()
    first, last = query(TIME_RANGE_QUERY).iloc[0]
    # Open on the hour with the most districts in an episode, so the map is not empty
    busiest = query(BUSIEST_HOUR_QUERY)
    start_at = busiest.iloc[0]["at"] if not busiest.empty else first
    start_at = min(max(start_at, first), last)

    with st.sidebar:
        st.header("Time")
        follow = st.toggle("Follow replay (refresh every 5 s)", help="Always show the latest hour in the database")
        day = st.date_input("Day (UTC)", value=start_at.date(), min_value=first.date(), max_value=last.date(), disabled=follow)
        hour = st.slider("Hour (UTC)", 0, 23, start_at.hour, disabled=follow)
        st.caption(f"Data from {first:%Y-%m-%d} to {last:%Y-%m-%d %H:%M} UTC")
        if not busiest.empty:
            st.caption(f"Opens on {start_at:%Y-%m-%d %H:%M}, when the most districts ({busiest.iloc[0]['districts']}) "
                       "have an episode.")

    if follow:
        @st.fragment(run_every="5s")
        def live():
            latest = query(TIME_RANGE_QUERY).iloc[0]["last"]
            show(latest, load_sensors(), districts)
        live()
    else:
        show(datetime.combine(day, time(hour), tzinfo=timezone.utc), sensors, districts)


if __name__ == "__main__":
    main()
