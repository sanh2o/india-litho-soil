"""Empirical taxonomies: GLiM lithology, Clay Mineralogy, Aquifers, and 18 SGFU provinces."""

from __future__ import annotations

from typing import Any

import numpy as np

# Exact legend order from Zenodo 1464846 dtm_lithology_usgs.ecotapestry_c_250m_s0..0cm_2014_v1.0.tif.csv
LITH_NAMES: dict[int, str] = {
    0: "NoData / Water",
    1: "Acid Plutonics (Granite/Granodiorite)",
    2: "Acid Volcanics (Rhyolite/Dacite)",
    3: "Basic Plutonics (Gabbro/Dolerite)",
    4: "Basic Volcanics (Deccan Basalt)",
    5: "Carbonate Sedimentary (Limestone/Dolomite)",
    6: "Evaporite (Salt/Gypsum Flats)",
    7: "Ice & Glaciers",
    8: "Intermediate Plutonics (Diorite)",
    9: "Intermediate Volcanics (Andesite)",
    10: "Metamorphics (Gneiss/Schist/Charnockite)",
    11: "Mixed Sedimentary Rocks",
    12: "Pyroclastics (Tuff/Ash)",
    13: "Siliciclastic Sedimentary (Sandstone/Shale)",
    14: "Unconsolidated Sediment (Alluvium/Sand)",
    15: "Undefined / Water",
}

LITH_COLORS: dict[int, str] = {
    0: "#e6e2d8",
    1: "#c76b6b",
    2: "#db8b7d",
    3: "#4f6272",
    4: "#3e4251",
    5: "#6ca6a1",
    6: "#e8e3d3",
    7: "#dceaf2",
    8: "#b88a7d",
    9: "#6d7484",
    10: "#8c6582",
    11: "#9c8d64",
    12: "#d19b6a",
    13: "#c99a54",
    14: "#d6c58b",
    15: "#dedad0",
}

# ISRIC SoilGrids WRB MostProbable codes (verified in 01_fetch_open_rasters if RAT/XML exists)
WRB_CODE_FALLBACK: dict[int, str] = {
    0: "Acrisols", 1: "Albeluvisols", 2: "Alisols", 3: "Andosols", 4: "Arenosols",
    5: "Calcisols", 6: "Cambisols", 7: "Chernozems", 8: "Cryosols", 9: "Durisols",
    10: "Ferralsols", 11: "Fluvisols", 12: "Gleysols", 13: "Gypsisols", 14: "Histosols",
    15: "Kastanozems", 16: "Leptosols", 17: "Lixisols", 18: "Luvisols", 19: "Nitisols",
    20: "Phaeozems", 21: "Planosols", 22: "Plinthosols", 23: "Podzols", 24: "Regosols",
    25: "Solonchaks", 26: "Solonetz", 27: "Stagnosols", 28: "Umbrisols", 29: "Vertisols",
    255: "NoData",
}

CLAY_MIN_NAMES: dict[int, str] = {
    0: "NoData",
    1: "2:1 Swelling Smectite (Black Cotton)",
    2: "1:1 Kaolinite & Fe/Al Oxide (Lateritic)",
    3: "Illitic / Mixed Alluvial & Deltaic Clay",
    4: "Mixed / Transitional Loam-Clay",
    5: "Coarse Sandy / Skeletal / Evaporitic",
}

CLAY_MIN_COLORS: dict[int, str] = {
    0: "#e6e2d8",
    1: "#3a3842",
    2: "#b44c33",
    3: "#487f82",
    4: "#c0934f",
    5: "#d9c998",
}

AQUIFER_NAMES: dict[int, str] = {
    0: "NoData",
    1: "Alluvial Unconsolidated (High Storage)",
    2: "Gondwana / Purana Sedimentary & Karst",
    3: "Deccan Basalt Multi-Flow Trap",
    4: "Precambrian Crystalline Hard Rock",
    5: "Himalayan / Fold-Thrust Mountain Springs",
    6: "Arid Sand / Evaporite / Saline Margin",
}

AQUIFER_COLORS: dict[int, str] = {
    0: "#e6e2d8",
    1: "#2f7a8b",
    2: "#8f6f44",
    3: "#484d5e",
    4: "#a35555",
    5: "#6c8496",
    6: "#d6ba78",
}

SGFU_LIST: list[dict[str, Any]] = [
    {"id": 1, "short": "Konkan Laterite", "name": "Konkan & West-Coast Laterite Belt", "color": "#a83c2a", "region": "Western Ghats", "summary": "High-monsoon ferricrete/jambha plateaus over basalt or charnockite; strongly acidic (pH 4.8–5.8), P-fixing 1:1 kaolinite-oxide soils with narrow valley paddy clays."},
    {"id": 2, "short": "Ghats Escarpment", "name": "Western Ghats Crest & Escarpment", "color": "#7b2f2c", "region": "Western Ghats", "summary": "Steep orographic rain-belt (>2,500 mm) driving rapid silica/base leaching, high forest topsoil SOC, shallow regolith, and acute landslide/runoff energy."},
    {"id": 3, "short": "Deccan Vertisols", "name": "Deccan Rain-Shadow Black Vertisols", "color": "#3d3c47", "region": "Deccan & Basalt", "summary": "Alkaline 2:1 smectite swelling clays weathered from Deccan basalt in <1,000 mm rain shadow; high PAWC and CEC, deep shrinkage cracks (bypass flow) and monsoon waterlogging."},
    {"id": 4, "short": "Vidarbha-Malwa Basalt", "name": "Vidarbha–Malwa Basalt-Rim & Vindhyan", "color": "#5d5866", "region": "Quadruple Junction", "summary": "Sub-humid eastern/northern Deccan basalt and trap-edge soils transitioning from deep cotton-soy clays to shallower stony uplands along Satpura/Vindhyan scarps."},
    {"id": 5, "short": "Bastar Craton Forest", "name": "Bastar & East-Vidarbha Craton Forest", "color": "#b85c3a", "region": "Quadruple Junction", "summary": "Precambrian granite-gneiss-ironstone basement hosting forested red-yellow Alfisols/Ultisols over gravelly murrum, fractured low-storage hard-rock aquifers."},
    {"id": 6, "short": "Gondwana Rift", "name": "Gondwana Rift Sandstone & Coal Forest", "color": "#c98b3e", "region": "Quadruple Junction", "summary": "NW–SE faulted Permian–Triassic sandstone/shale grabens (Pranhita–Godavari, Mahanadi, Damodar) with deeper porous sedimentary aquifers and sandier acidic forest loams."},
    {"id": 7, "short": "Chhattisgarh Purana", "name": "Chhattisgarh & Purana Sedimentary Basin", "color": "#7a945b", "region": "Quadruple Junction", "summary": "Flat Proterozoic limestone-shale-quartzite basins forming the classic Bhata–Matasi–Dorsa–Kanhar toposequence — India's central Rice Bowl."},
    {"id": 8, "short": "Dharwar Chalka", "name": "Dharwar Granite-Gneiss Red Chalka", "color": "#c46b53", "region": "Deccan & Basalt", "summary": "Semi-arid crystalline shield (Telangana, Karnataka, Rayalaseema) with sandy-loam red soils, low PAWC, tank cascades, and brittle fractured-rock groundwater."},
    {"id": 9, "short": "Eastern Ghats", "name": "Eastern Ghats Granulite & Laterite Hills", "color": "#94524a", "region": "Peninsula & Coast", "summary": "Folded charnockite/khondalite hill belt with gravelly leached forest slopes, valley tank-fed rice, and high erosion sensitivity during cyclones."},
    {"id": 10, "short": "Coastal Deltas", "name": "East-Coast, Godavari & Kuttanad Deltas", "color": "#3c7c80", "region": "Peninsula & Coast", "summary": "Fine illitic/mixed alluvial-marine clays in major river deltas and backwaters; fertile but exposed to drainage congestion, salinity, and acid-sulfate pockets."},
    {"id": 11, "short": "Western IGP", "name": "Western Indo-Gangetic Calcareous Alluvium", "color": "#d4bc73", "region": "Great Plains", "summary": "Thick Quaternary Himalayan alluvium under semi-arid/sub-humid climate; neutral-to-alkaline (pH 7.2–8.4), calcareous/kankar prone, heavily groundwater-irrigated."},
    {"id": 12, "short": "Lower Gangetic", "name": "Middle & Lower Gangetic Floodplain / Tal", "color": "#789982", "region": "Great Plains", "summary": "Finer illitic silt-clay alluvium with flood-renewed diara and seasonal tal backswamps; deeper monsoon moisture, lower pH eastward, under-realized yield gap."},
    {"id": 13, "short": "Brahmaputra Alluvium", "name": "Brahmaputra–Barak Acidic Foreland", "color": "#558a6d", "region": "Northeast", "summary": "Active tectonic braidplain constantly reset by Himalayan sediment; unlike western IGP, high rain keeps these young Entisols/Inceptisols acidic (pH 4.8–6.0)."},
    {"id": 14, "short": "Meghalaya Karst", "name": "Meghalaya–Karbi Shield & Karst Plateau", "color": "#6d5c82", "region": "Northeast", "summary": "Detached Peninsular Precambrian gneiss block capped by marine limestone and sandstone; extreme rainfall, karst conduits, and ultra-leached acidic plateau soils."},
    {"id": 15, "short": "NE Flysch Hills", "name": "Arunachal & Indo-Burman Flysch Belt", "color": "#4e6347", "region": "Northeast", "summary": "Young crumpled Tertiary shale/sandstone ranges (Nagaland, Manipur, Mizoram, Tripura, Arunachal foothills); steep, landslide-prone, Al-toxic acidic Ultisols."},
    {"id": 16, "short": "Thar Aridisols", "name": "Thar Desert & Arid Sandy Plains", "color": "#e3cfa0", "region": "West Arid", "summary": "Wind-reworked quartz sands and weak calcareous Aridisols (<400 mm rain); extreme permeability, minimal SOC (<3 g/kg), wind erosion, and scarce recharge."},
    {"id": 17, "short": "Rann Evaporites", "name": "Kutch Rann & Coastal Evaporite Flats", "color": "#dbd9cf", "region": "West Arid", "summary": "Hyper-saline mudflats, gypsum/halite crusts, and alkaline salt margins bordering Banni grasslands; drainage-blocked and inhospitable to conventional crops."},
    {"id": 18, "short": "Himalaya Alpine", "name": "Western, Central & Trans-Himalaya Alpine", "color": "#73899e", "region": "Himalaya", "summary": "High-relief crystalline, sedimentary, and glacial terrain (>1,500 m); shallow skeletal Leptosols/Cambisols, cryic/cool SOC accumulation, spring-fed hydrology."},
]

SGFU_BY_ID: dict[int, dict[str, Any]] = {s["id"]: s for s in SGFU_LIST}
SGFU_COLORS: dict[int, str] = {0: "#e6e2d8", **{s["id"]: s["color"] for s in SGFU_LIST}}


def classify_clay_mineralogy(
    clay: np.ndarray,
    sand: np.ndarray,
    ph: np.ndarray,
    cec_per_clay: np.ndarray,
    cfvo: np.ndarray,
    lith: np.ndarray,
    valid: np.ndarray,
) -> np.ndarray:
    """Deterministic empirical clay-mineralogy proxy (1..5)."""
    out = np.zeros(valid.shape, dtype=np.uint8)
    # Default to mixed transitional
    out[valid] = 4

    # Coarse sandy / skeletal / evaporitic
    coarse = valid & ((sand >= 55.0) | (cfvo >= 20.0) | (lith == 6))
    out[coarse] = 5

    # Illitic / mixed alluvial & deltaic clay
    illitic = valid & (lith == 14) & (clay >= 22.0) & (ph >= 6.0) & (sand < 55.0)
    out[illitic] = 3

    # 1:1 Kaolinite & Fe/Al oxide (strongly weathered acidic clay/loam, SOC-corrected CEC/clay)
    kaol = valid & (ph < 6.3) & (cec_per_clay < 58.0) & (sand < 60.0)
    out[kaol] = 2

    # 2:1 Swelling smectite (high-clay, high mineral activity or alkaline basalt)
    smec = valid & (clay >= 32.0) & ((cec_per_clay >= 68.0) | ((lith == 4) & (ph >= 6.8)))
    out[smec] = 1
    return out


def classify_aquifer_archetype(
    lith: np.ndarray,
    elev: np.ndarray,
    slope: np.ndarray,
    aridity: np.ndarray,
    sand: np.ndarray,
    lons: np.ndarray,
    valid: np.ndarray,
) -> np.ndarray:
    """Deterministic hydrogeological aquifer archetype (1..6)."""
    lon2d = np.broadcast_to(lons[None, :], valid.shape)
    out = np.zeros(valid.shape, dtype=np.uint8)
    # Default hard rock crystalline for Peninsular basement
    out[valid] = 4

    sed = valid & np.isin(lith, [5, 11, 13]) & (elev < 1500.0)
    out[sed] = 2

    basalt = valid & np.isin(lith, [4, 9])
    out[basalt] = 3

    alluv = valid & (lith == 14) & (aridity >= 0.25)
    out[alluv] = 1

    arid = valid & ((lith == 6) | ((aridity < 0.25) & (sand >= 45.0)))
    out[arid] = 6

    mtn = valid & (
        (elev >= 1500.0)
        | ((lon2d > 92.2) & (slope > 1.0) & np.isin(lith, [10, 11, 13]))
    )
    out[mtn] = 5
    return out


def classify_sgfu(
    *,
    lith: np.ndarray,
    clay_min: np.ndarray,
    clay: np.ndarray,
    sand: np.ndarray,
    ph: np.ndarray,
    soc: np.ndarray,
    elev: np.ndarray,
    slope: np.ndarray,
    rain: np.ndarray,
    aridity: np.ndarray,
    lats: np.ndarray,
    lons: np.ndarray,
    valid: np.ndarray,
) -> np.ndarray:
    """Classify every valid 0.04° India cell into 1 of 18 interpretable SGFU provinces."""
    lat2d = np.broadcast_to(lats[:, None], valid.shape)
    lon2d = np.broadcast_to(lons[None, :], valid.shape)

    out = np.zeros(valid.shape, dtype=np.uint8)
    # Safe baseline defaults before hierarchical overrides
    out[valid] = 8  # Dharwar Chalka / red crystalline fallback

    # 11 / 12: Great Plains Alluvium (west vs middle/lower)
    igp = valid & (lith == 14) & (lat2d >= 22.0) & (lon2d >= 73.0) & (lon2d <= 89.5)
    out[igp & (lon2d < 80.5)] = 11
    out[igp & (lon2d >= 80.5)] = 12

    # 10: East-Coast & Kuttanad Deltas (coastal alluvium / low elev)
    coastal_delta = valid & (
        ((lith == 14) & (lat2d < 22.0) & (elev < 120.0) & ((lon2d >= 79.0) | (lat2d < 11.5)))
        | ((lat2d < 10.6) & (lon2d < 77.2) & (elev < 60.0))
    )
    out[coastal_delta] = 10

    # 13: Brahmaputra-Barak Acidic Foreland Alluvium (NE plains)
    ne_alluv = valid & (lon2d >= 89.5) & (lat2d >= 23.8) & (lat2d <= 28.0) & (elev < 250.0) & ((lith == 14) | (ph < 6.2))
    out[ne_alluv] = 13

    # 14: Meghalaya & Karbi Shield + Karst Plateau
    megh = valid & (lon2d >= 89.8) & (lon2d <= 93.7) & (lat2d >= 25.0) & (lat2d <= 26.6) & (elev >= 250.0)
    out[megh] = 14

    # 15: Arunachal & Indo-Burman Flysch Belt (NE hills)
    ne_flysch = valid & (lon2d >= 91.5) & (
        ((lat2d >= 21.8) & (lat2d <= 26.8) & (lon2d >= 92.2) & (elev >= 180.0))
        | ((lat2d > 26.8) & (elev >= 250.0) & (elev < 2200.0))
    ) & (~megh)
    out[ne_flysch] = 15

    # 16: Thar Desert & Arid Sandy Plains
    thar = valid & (lat2d >= 23.5) & (lat2d <= 30.8) & (lon2d <= 75.8) & (
        (rain < 480.0) | ((aridity < 0.28) & (sand >= 45.0))
    )
    out[thar] = 16

    # 17: Kutch Rann & Coastal Evaporite Flats
    rann = valid & (lat2d >= 22.8) & (lat2d <= 24.9) & (lon2d >= 68.2) & (lon2d <= 72.1) & (
        (lith == 6) | ((elev < 35.0) & (rain < 660.0))
    )
    out[rann] = 17

    # 4: Vidarbha-Malwa Basalt-Rim & Vindhyan
    vid_malwa = valid & (lat2d >= 19.6) & (lat2d <= 26.0) & (lon2d >= 74.0) & (lon2d <= 80.5) & np.isin(lith, [4, 9, 11, 13])
    out[vid_malwa] = 4

    # 3: Deccan Rain-Shadow Black Vertisols (basalt/smectite dry side)
    deccan_vert = valid & (lat2d >= 14.5) & (lat2d <= 24.5) & (lon2d >= 73.8) & (lon2d <= 80.0) & (
        ((lith == 4) & (rain < 1200.0)) | ((clay_min == 1) & (ph >= 6.8))
    )
    out[deccan_vert] = 3

    # 7: Chhattisgarh & Purana Sedimentary Basin (flat limestone/shale/mixed)
    cg_purana = valid & (
        ((lat2d >= 19.8) & (lat2d <= 23.2) & (lon2d >= 80.5) & (lon2d <= 84.0) & np.isin(lith, [5, 11, 13]))
        | ((lat2d >= 13.8) & (lat2d <= 16.9) & (lon2d >= 77.3) & (lon2d <= 80.0) & np.isin(lith, [5, 11, 13]))
    )
    out[cg_purana] = 7

    # 6: Gondwana Rift Sandstone & Coal Forest (Pranhita-Godavari, Mahanadi, Damodar)
    gondwana = valid & (
        ((lat2d >= 16.8) & (lat2d <= 20.6) & (lon2d >= 78.7) & (lon2d <= 81.8) & np.isin(lith, [11, 13]))
        | ((lat2d >= 21.0) & (lat2d <= 24.2) & (lon2d >= 81.5) & (lon2d <= 87.2) & np.isin(lith, [13]))
    ) & (~cg_purana)
    out[gondwana] = 6

    # 5: Bastar & East-Vidarbha Craton Forest (Precambrian granite/gneiss/meta)
    bastar = valid & (lat2d >= 18.4) & (lat2d <= 23.6) & (lon2d >= 79.6) & (lon2d <= 85.8) & np.isin(lith, [1, 2, 3, 8, 10])
    out[bastar] = 5

    # 9: Eastern Ghats Granulite & Laterite Hills
    e_ghats = valid & (lat2d >= 11.5) & (lat2d <= 20.6) & (lon2d >= 78.8) & (lon2d <= 86.2) & (elev >= 180.0) & (slope >= 0.45) & np.isin(lith, [1, 3, 10])
    out[e_ghats] = 9

    # 1: Konkan & West-Coast Laterite Belt
    konkan = valid & (lat2d >= 8.2) & (lat2d <= 20.5) & (lon2d <= 76.6) & (rain >= 1700.0) & (elev < 450.0) & (
        (lon2d <= 74.1) | ((lat2d < 13.5) & (lon2d <= 75.8))
    )
    out[konkan] = 1

    # 2: Western Ghats Crest & Escarpment
    ghats_crest = valid & (lat2d >= 8.2) & (lat2d <= 20.6) & (lon2d <= 77.6) & (rain >= 1500.0) & (
        (elev >= 450.0) | (slope >= 1.1)
    ) & ((lat2d >= 14.0) & (lon2d <= 75.2) | ((lat2d < 14.0) & (lon2d <= 77.5)))
    out[ghats_crest] = 2

    # 18: Western, Central & Trans-Himalaya Alpine (top override for high relief)
    himalaya = valid & (lat2d >= 26.5) & (elev >= 1400.0)
    out[himalaya] = 18

    return out
