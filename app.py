import os
import base64
import datetime

import requests
import pandas as pd
import streamlit as st
import pydeck as pdk

# Optional auto-refresh component
try:
    from streamlit_autorefresh import st_autorefresh
except ImportError:
    st_autorefresh = None

# --------------------------------------------------------------------
# CONFIG
# --------------------------------------------------------------------
st.set_page_config(page_title="Bay Wheels – Live Dashboard", layout="wide")

MAPBOX_TOKEN = st.secrets["MAPBOX"]["MAPBOX_TOKEN"]
GBFS_URL = "https://gbfs.lyft.com/gbfs/2.3/bay/gbfs.json"

# --------------------------------------------------------------------
# STYLE
# --------------------------------------------------------------------
st.markdown("""
<style>
    .block-container {
        padding-top: 3rem;
        padding-left: 1rem;
        padding-right: 1rem;
    }
    .map-legend {
        position: absolute;
        top: 110px;
        right: 40px;
        background-color: rgba(255, 255, 255, 0.92);
        padding: 8px 10px;
        border-radius: 8px;
        box-shadow: 0 0 8px rgba(0,0,0,0.15);
        font-size: 12px;
        z-index: 9999;
    }
    .map-legend-item {
        display: flex;
        align-items: center;
        gap: 6px;
        margin-bottom: 3px;
    }
    .map-legend-swatch {
        width: 14px;
        height: 14px;
        border-radius: 50%;
    }
</style>
""", unsafe_allow_html=True)

# --------------------------------------------------------------------
# HELPERS
# --------------------------------------------------------------------
def load_png(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")

def compute_view(df, zoom_choice):
    if zoom_choice == "San Francisco":
        return dict(lat=37.7749, lon=-122.4194, zoom=12.8)
    if zoom_choice == "Oakland":
        return dict(lat=37.8044, lon=-122.2712, zoom=12.5)
    if zoom_choice == "San Jose":
        return dict(lat=37.3382, lon=-121.8863, zoom=12.2)

    med = df["longitude"].median()
    if -122.52 <= med <= -122.33:
        return dict(lat=37.7749, lon=-122.4194, zoom=12.8)
    elif -122.33 < med <= -122.00:
        return dict(lat=37.8044, lon=-122.2712, zoom=12.5)
    else:
        return dict(lat=37.3382, lon=-121.8863, zoom=12.2)

def lerp(a, b, t):
    return a + (b - a) * t

# --------------------------------------------------------------------
# ICONS — Station + Dockless
# --------------------------------------------------------------------
ICON_ATLAS = "assets/Icon-60_3x.webp"
ICON_MAPPING = {
    "bike": {
        "x": 0, "y": 0,
        "width": 180, "height": 180,
        "anchorY": 180
    }
}

# Dockless icon (real PNG file)
ICON_DOCKLESS = "assets/bike_v2.png"
DOCKLESS_MAPPING = {
    "dockless": {
        "x": 0, "y": 0,
        "width": 1200, "height": 1200,
        "anchorY": 1200
    }
}

DOCKLESS_SIZE = 30   # <--- per your choice (Option B)

# --------------------------------------------------------------------
# PAGE LAYOUT
# --------------------------------------------------------------------
left, right = st.columns([7, 3], gap="large")

# --------------------------------------------------------------------
# HEADER
# --------------------------------------------------------------------
with left:
    logo_path = "assets/baywheels_clean.png"
    if os.path.exists(logo_path):
        encoded = load_png(logo_path)
        st.markdown(
            f"""
            <div style="display:flex; align-items:center; gap:16px; margin-bottom:12px;">
                <img src="data:image/png;base64,{encoded}" style="height:60px;">
                <h1 style="margin:0;padding:0;">Live Dashboard</h1>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.title("Live Dashboard")

# --------------------------------------------------------------------
# GBFS LOADERS
# --------------------------------------------------------------------
def get_feed(feeds, name):
    for f in feeds:
        if f["name"] == name:
            return f["url"]
    return None

@st.cache_data(ttl=30)
def load_station_data():
    root = requests.get(GBFS_URL).json()
    feeds = root["data"]["en"]["feeds"]

    info = requests.get(get_feed(feeds, "station_information")).json()["data"]["stations"]
    status = requests.get(get_feed(feeds, "station_status")).json()["data"]["stations"]

    df = pd.DataFrame(info).merge(pd.DataFrame(status), on="station_id")

    df["latitude"] = df["lat"].astype(float)
    df["longitude"] = df["lon"].astype(float)
    df["capacity"] = df["capacity"].astype(float)

    df["num_bikes_available"] = df["num_bikes_available"].astype(float)
    df["num_ebikes_available"] = df.get("num_ebikes_available", 0).astype(float)
    df["num_docks_available"] = df["num_docks_available"].astype(float)

    df["utilization"] = (
        df["num_bikes_available"] / df["capacity"].replace(0, pd.NA)
    ).fillna(0).clip(0, 1)

    df["ebike_share"] = (
        df["num_ebikes_available"] / df["num_bikes_available"].replace(0, pd.NA)
    ).fillna(0).clip(0, 1)

    df["utilization_str"] = (df["utilization"] * 100).round().astype(int).astype(str) + "%"
    df["ebike_share_str"] = (df["ebike_share"] * 100).round().astype(int).astype(str) + "%"

    df["is_empty"] = df["num_bikes_available"] == 0
    df["is_full"] = df["num_docks_available"] == 0

    return df

@st.cache_data(ttl=30)
def load_free_bikes():
    try:
        root = requests.get(GBFS_URL).json()
        feeds = root["data"]["en"]["feeds"]
        bikes = requests.get(get_feed(feeds, "free_bike_status")).json()["data"]["bikes"]
    except Exception:
        return pd.DataFrame()

    if not bikes:
        return pd.DataFrame()

    df_free = pd.DataFrame(bikes)
    df_free["latitude"] = df_free["lat"].astype(float)
    df_free["longitude"] = df_free["lon"].astype(float)
    df_free["is_disabled"] = df_free.get("is_disabled", 0).astype(int)
    df_free["is_reserved"] = df_free.get("is_reserved", 0).astype(int)

    df_free = df_free[(df_free["is_disabled"] == 0) &
                      (df_free["is_reserved"] == 0)]

    if df_free.empty:
        return df_free

    df_free["is_hybrid_ebike"] = True
    return df_free

with st.spinner("Loading Bay Wheels data…"):
    df = load_station_data()
    df_free = load_free_bikes()

df_free_hybrid = df_free[df_free["is_hybrid_ebike"]] if not df_free.empty else pd.DataFrame()

# --------------------------------------------------------------------
# SIDEBAR
# --------------------------------------------------------------------
with right:

    st.caption(f"**As of:** {datetime.datetime.now():%Y-%m-%d %H:%M:%S}")

    st.markdown("### ℹ️ About this dashboard")
    with st.expander("What is this dashboard?"):
        st.write("""
            Real-time Bay Wheels dashboard using Lyft’s GBFS feed.

            • Classic + E-bikes at stations  
            • Dockless hybrid/e-bikes  
            • Utilization & e-bike share visualization  
            • Quick zoom  
            • Automatic refresh  
        """)

    st.markdown("### Quick Zoom")
    zoom_choice = st.radio(
        "Jump to region:",
        ["Auto", "San Francisco", "Oakland", "San Jose"],
    )

    st.markdown("### System Snapshot")
    station_bikes = int(df["num_bikes_available"].sum())
    station_ebikes = int(df["num_ebikes_available"].sum())
    station_classic = station_bikes - station_ebikes
    dockless_count = len(df_free_hybrid)
    total_system_bikes = station_classic + station_ebikes + dockless_count

    c1, c2 = st.columns(2)
    c3, c4 = st.columns(2)

    c1.metric("Classic Bikes (Docked)", f"{station_classic:,}")
    c2.metric("E-Bikes (Docked)", f"{station_ebikes:,}")
    c3.metric("Dockless Hybrid/E-Bikes", f"{dockless_count:,}")
    c4.metric("Total Bikes (All Types)", f"{total_system_bikes:,}")

    st.caption("Classic + E-bikes counted at stations; hybrids from dockless feed.")

    st.markdown("### Map Controls")
    color_mode = st.radio("Color mode", ["Utilization", "E-bike Share"], horizontal=True)

    status_filter = st.radio(
        "Filter stations",
        ["All", "Empty", "Full", "Low Bikes", "Low Docks"],
        horizontal=True,
    )

    st.markdown("### Auto-refresh")
    auto_refresh = st.checkbox("Enable auto-refresh", value=False)
    refresh_interval = st.selectbox(
        "Refresh interval (seconds)",
        [15, 30, 60, 120],
        index=1,
        disabled=not auto_refresh,
    )

    if auto_refresh and st_autorefresh:
        st_autorefresh(interval=refresh_interval * 1000, key="autorefresh")

# --------------------------------------------------------------------
# FILTER DATA
# --------------------------------------------------------------------
df_map = df.copy()
if status_filter == "Empty":
    df_map = df[df["is_empty"]]
elif status_filter == "Full":
    df_map = df[df["is_full"]]
elif status_filter == "Low Bikes":
    df_map = df[df["num_bikes_available"] <= 2]
elif status_filter == "Low Docks":
    df_map = df[df["num_docks_available"] <= 2]

# --------------------------------------------------------------------
# COLOR RAMPS
# --------------------------------------------------------------------
def color_util(u):
    if pd.isna(u): return [160, 160, 160, 120]
    u = max(0, min(1, float(u)))
    if u < 0.5:
        t = u / 0.5
        r, g, b = lerp(106,255,t), lerp(13,0,t), lerp(173,255,t)
    else:
        t = (u - 0.5) / 0.5
        r, g, b = 255, 0, lerp(255,0,t)
    return [int(r), int(g), int(b), 120]

def color_ebike(s):
    if pd.isna(s): return [200, 200, 200, 120]
    s = max(0, min(1, float(s)))
    if s < 0.5:
        t = s / 0.5
        r, g, b = 255, lerp(0,255,t), 0
    else:
        t = (s - 0.5) / 0.5
        r, g, b = lerp(255,0,t), 255, 0
    return [int(r), int(g), int(b), 120]

# --------------------------------------------------------------------
# MAP BUILDER
# --------------------------------------------------------------------
def build_map(df_map, mode, zoom_choice, df_free_hybrid):

    df_map = df_map.copy()

    if mode == "Utilization":
        df_map["color"] = df_map["utilization"].apply(color_util)
    else:
        df_map["color"] = df_map["ebike_share"].apply(color_ebike)

    df_map["radius"] = 16 + df_map["capacity"] * 1.3

    # 1. Station icons (bottom)
    station_layer = pdk.Layer(
        "IconLayer",
        data=df_map.assign(icon_name="bike"),
        get_icon="icon_name",
        get_position=["longitude", "latitude"],
        get_size=15.0,
        icon_atlas=ICON_ATLAS,
        icon_mapping=ICON_MAPPING,
        pickable=False,
    )

    # 2. Colored circles (middle)
    circle_layer = pdk.Layer(
        "ScatterplotLayer",
        data=df_map,
        get_position=["longitude","latitude"],
        get_fill_color="color",
        get_radius="radius",
        pickable=True,
    )

    layers = [station_layer, circle_layer]

    # 3. Dockless bikes ON TOP
    if df_free_hybrid is not None and not df_free_hybrid.empty:
        dockless_layer = pdk.Layer(
            "IconLayer",
            data=df_free_hybrid.assign(icon_name="dockless"),
            get_icon="icon_name",
            get_position=["longitude", "latitude"],
            get_size=DOCKLESS_SIZE,
            icon_atlas=ICON_DOCKLESS,
            icon_mapping=DOCKLESS_MAPPING,
            pickable=True,
        )
        layers.append(dockless_layer)

    view_info = compute_view(df_map, zoom_choice)

    return pdk.Deck(
        map_provider="mapbox",
        map_style="mapbox://styles/mapbox/light-v11",
        api_keys={"mapbox": MAPBOX_TOKEN},
        initial_view_state=pdk.ViewState(
            latitude=view_info["lat"],
            longitude=view_info["lon"],
            zoom=view_info["zoom"],
        ),
        layers=layers,
        tooltip={
            "style": {"backgroundColor": "steelblue", "color": "white"},
            "html": "<b>{name}</b><br/>"
                    "Classic bikes: {num_bikes_available}<br/>"
                    "E-bikes: {num_ebikes_available}<br/>"
                    "Docks free: {num_docks_available}<br/>"
                    "Utilization: {utilization_str}"
        }
    )

# --------------------------------------------------------------------
# LEFT — MAP + RAW TABLE
# --------------------------------------------------------------------
with left:
    st.markdown("### Live Map")

    # Legend
    legend_html = """
        <div class="map-legend">
            <div class="map-legend-title">Legend</div>
            <div class="map-legend-item">
                <div class="map-legend-swatch" style="background:#6A0DAD;"></div>
                <div>Low utilization</div>
            </div>
            <div class="map-legend-item">
                <div class="map-legend-swatch" style="background:#FF00FF;"></div>
                <div>Medium utilization</div>
            </div>
            <div class="map-legend-item">
                <div class="map-legend-swatch" style="background:#FF0000;"></div>
                <div>High utilization</div>
            </div>
            <div class="map-legend-item">
                <img src="assets/bike_v2.png" width="14" height="14">
                <div>Dockless hybrid/e-bikes</div>
            </div>
        </div>
    """
    st.markdown(legend_html, unsafe_allow_html=True)

    st.pydeck_chart(
        build_map(df_map, color_mode, zoom_choice, df_free_hybrid),
        use_container_width=True,
        height=720,
    )

    st.markdown("### Raw Station Data")
    st.dataframe(df.sort_values("name"), use_container_width=True, height=450)
