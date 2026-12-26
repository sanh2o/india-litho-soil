"""Shared Pan-India 0.04 deg (~4.4 km) master grid aligned to IndiaGeoHarness DEM."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from rasterio.transform import from_bounds

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DERIVED_DIR = DATA_DIR / "derived"
SENTINEL_DIR = DATA_DIR / "sentinel"

DEM_4KM_JSON = Path("IndiaGeoHarness/main/data/india_dem_4km.json")
SOI_BOUNDARY_JSON = Path("IndiaGeoHarness/main/data/infra_timeline/india_soi_boundary.json")
INDIA_WATER_JS = Path("IndiaWaterSim/main/india_water_data.js")
CAMELS_ZIP = Path("GlobalFloodBench/main/state/g6/india.zip")
DATAMEET_DIST_SHP = Path("hydrodata/raw/datameet_maps/Districts/Census_2011/2011_Dist.shp")
DISTRICTS_META_JSON = Path("TeraIndia/main/themes/monsoon-water/results/districts_meta.json")
DISTRICT_CLIMATE_JSON = Path("TeraIndia/main/themes/monsoon-water/results/district_climate_metrics.json")
OSM_QUARRIES_PARQUET = Path("hydrodata/derived/osm_spine/quarries.parquet")
OSM_FORESTS_PARQUET = Path("hydrodata/derived/osm_spine/protected_forests.parquet")
MASTER_NPZ = DERIVED_DIR / "india_lithosoil_4km.npz"

# Exact IndiaGeoHarness 0.04° grid geometry
LAT_MIN = 6.0
LAT_MAX = 37.6
LON_MIN = 68.0
LON_MAX = 97.6
STEP_DEG = 0.04
ROWS = 790
COLS = 740
INDIA_BOUNDS = (LON_MIN, LAT_MIN, LON_MAX, LAT_MAX)
TRANSFORM_4KM = from_bounds(LON_MIN, LAT_MIN, LON_MAX, LAT_MAX, COLS, ROWS)


@dataclass(frozen=True)
class GridSpec:
    rows: int = ROWS
    cols: int = COLS
    lon_min: float = LON_MIN
    lon_max: float = LON_MAX
    lat_min: float = LAT_MIN
    lat_max: float = LAT_MAX
    step_deg: float = STEP_DEG

    @property
    def transform(self):
        return from_bounds(self.lon_min, self.lat_min, self.lon_max, self.lat_max, self.cols, self.rows)

    def lats(self) -> np.ndarray:
        # Row 0 = north (lat_max - step/2), row rows-1 = south (lat_min + step/2)
        return self.lat_max - (np.arange(self.rows) + 0.5) * self.step_deg

    def lons(self) -> np.ndarray:
        return self.lon_min + (np.arange(self.cols) + 0.5) * self.step_deg

    def lat_lon_to_rc(self, lat: float, lon: float) -> tuple[int, int]:
        r = int((self.lat_max - lat) / self.step_deg)
        c = int((lon - self.lon_min) / self.step_deg)
        return r, c

    def in_bounds(self, r: int, c: int) -> bool:
        return 0 <= r < self.rows and 0 <= c < self.cols

    def cell_area_km2(self) -> np.ndarray:
        lats = self.lats()
        dy_km = self.step_deg * 111.195
        dx_km = self.step_deg * 111.195 * np.cos(np.deg2rad(lats))
        return np.repeat((dy_km * dx_km)[:, None], self.cols, axis=1).astype(np.float32)


def load_dem_4km() -> tuple[np.ndarray, np.ndarray]:
    """Load IndiaGeoHarness 4km Copernicus GLO-90 DEM -> (elev_m float32, valid_mask bool)."""
    d = json.loads(DEM_4KM_JSON.read_text())
    assert d["rows"] == ROWS and d["cols"] == COLS, f"DEM shape mismatch: {d['rows']}x{d['cols']}"
    assert abs(d["lat_min"] - LAT_MIN) < 1e-6 and abs(d["lon_min"] - LON_MIN) < 1e-6
    raw = np.frombuffer(base64.b64decode(d["data_b64"]), dtype="<i2").reshape((ROWS, COLS))
    nodata = d["nodata"]
    valid = raw != nodata
    elev = raw.astype(np.float32)
    elev[~valid] = np.nan
    return elev, valid


def compute_slope_deg(elev_m: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Compute terrain slope (degrees) using latitude-corrected metric spacing."""
    spec = GridSpec()
    lats = spec.lats()
    dy_m = spec.step_deg * 111195.0
    dx_m = spec.step_deg * 111195.0 * np.cos(np.deg2rad(lats))[:, None]
    filled = np.where(np.isfinite(elev_m), elev_m, 0.0).astype(np.float32)
    dz_dr = np.gradient(filled, axis=0) / dy_m
    dz_dc = np.gradient(filled, axis=1) / dx_m
    slope = np.rad2deg(np.arctan(np.hypot(dz_dr, dz_dc))).astype(np.float32)
    slope[~valid_mask] = np.nan
    return slope


def query_master_grid(lat: float, lon: float, npz_data: Any = None) -> dict[str, Any]:
    """Sample all layers at (lat, lon) from india_lithosoil_4km.npz."""
    from .taxonomy import AQUIFER_NAMES, CLAY_MIN_NAMES, LITH_NAMES, SGFU_BY_ID, WRB_CODE_FALLBACK

    spec = GridSpec()
    r, c = spec.lat_lon_to_rc(lat, lon)
    if not spec.in_bounds(r, c):
        return {"ok": False, "error": "Outside India grid bounds [68.0–97.6 E, 6.0–37.6 N]"}
    close = False
    if npz_data is None:
        npz_data = np.load(MASTER_NPZ)
        close = True
    try:
        if not bool(npz_data["valid"][r, c]):
            return {"ok": False, "error": "Outside India land mask", "lat": lat, "lon": lon, "row": r, "col": c}
        def fval(key: str, nd: int = 2) -> float | None:
            if key not in npz_data.files:
                return None
            v = float(npz_data[key][r, c])
            return None if not np.isfinite(v) else round(v, nd)

        def ival(key: str) -> int:
            return int(npz_data[key][r, c]) if key in npz_data.files else 0

        lith = ival("lith_code")
        clay_min = ival("clay_min")
        aq = ival("aquifer_code")
        sgfu = ival("sgfu_id")
        wrb = ival("wrb_code")
        sgfu_info = SGFU_BY_ID.get(sgfu, {})

        return {
            "ok": True,
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "cell_lat": round(float(spec.lats()[r]), 4),
            "cell_lon": round(float(spec.lons()[c]), 4),
            "elevation_m": fval("elev_m", 1),
            "slope_deg": fval("slope_deg", 2),
            "annual_rain_mm": fval("rain_mm", 0),
            "jjas_rain_mm": fval("jjas_mm", 0),
            "pet_mm": fval("pet_mm", 0),
            "aridity_p_pet": fval("aridity", 2),
            "lith_code": lith,
            "lithology": LITH_NAMES.get(lith, "Unknown"),
            "wrb_code": wrb,
            "wrb_soil_group": WRB_CODE_FALLBACK.get(wrb, f"WRB-{wrb}" if wrb else "Unknown"),
            "clay_0_5_pct": fval("clay_0_5", 1),
            "clay_30_60_pct": fval("clay_30_60", 1),
            "sand_pct": fval("sand_0_5", 1),
            "silt_pct": fval("silt_0_5", 1),
            "ph": fval("ph_0_5", 2),
            "soc_g_kg": fval("soc_0_5", 2),
            "cec_cmol_kg": fval("cec_0_5", 2),
            "cec_per_clay": fval("cec_per_clay", 1),
            "bulk_density_g_cm3": fval("bdod_0_5", 2),
            "coarse_frag_pct": fval("cfvo_0_5", 1),
            "pawc_mm_m": fval("pawc_mm_m", 1),
            "bdr_cm": fval("bdr_cm", 1),
            "bdt_m": fval("bdt_m", 1),
            "grace_tws_mm_yr": fval("grace_tws_mm_yr", 2),
            "clay_min_code": clay_min,
            "clay_mineralogy": CLAY_MIN_NAMES.get(clay_min, "Unknown"),
            "aquifer_code": aq,
            "aquifer_archetype": AQUIFER_NAMES.get(aq, "Unknown"),
            "sgfu_id": sgfu,
            "sgfu_name": sgfu_info.get("name", "Unknown"),
            "sgfu_short": sgfu_info.get("short", "Unknown"),
            "sgfu_summary": sgfu_info.get("summary", ""),
        }
    finally:
        if close:
            npz_data.close()
