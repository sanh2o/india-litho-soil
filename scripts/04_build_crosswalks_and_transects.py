#!/usr/bin/env python3
"""Build 511-basin IndiaWaterSim crosswalk (+ CAMELS-IND validation), 641-district IndiaAgriSim crosswalk, and 5 transects."""

from __future__ import annotations

import csv
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from rasterio.features import rasterize
from scipy.stats import pearsonr, spearmanr
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.prepared import prep

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithosoil.grid import (
    CAMELS_ZIP,
    COLS,
    DATAMEET_DIST_SHP,
    DERIVED_DIR,
    GridSpec,
    INDIA_WATER_JS,
    MASTER_NPZ,
    OSM_FORESTS_PARQUET,
    OSM_QUARRIES_PARQUET,
    ROWS,
    TRANSFORM_4KM,
    query_master_grid,
)
from lithosoil.shp_reader import read_shapefile
from lithosoil.taxonomy import AQUIFER_NAMES, CLAY_MIN_NAMES, LITH_NAMES, SGFU_BY_ID


def _mode_code(arr: np.ndarray, valid_vals: np.ndarray | None = None) -> int:
    vals = arr[valid_vals] if valid_vals is not None else arr
    vals = vals[vals > 0]
    if vals.size == 0:
        return 0
    u, c = np.unique(vals, return_counts=True)
    return int(u[np.argmax(c)])


def _safe_mean(arr: np.ndarray, mask: np.ndarray) -> float | None:
    vals = arr[mask]
    vals = vals[np.isfinite(vals)]
    return round(float(np.mean(vals)), 2) if vals.size else None


def _safe_med(arr: np.ndarray, mask: np.ndarray) -> float | None:
    vals = arr[mask]
    vals = vals[np.isfinite(vals)]
    return round(float(np.median(vals)), 2) if vals.size else None


def _poly_from_iws_coords(poly_coords: Any) -> Polygon | MultiPolygon | None:
    """Convert IndiaWaterSim polys[i] coordinate rings to Shapely geometry."""
    if not poly_coords:
        return None
    # Detect whether poly_coords is list of rings [[lon,lat], ...] or list of polygons
    try:
        first = poly_coords[0]
        if isinstance(first[0], (int, float)):
            p = Polygon(poly_coords)
            return p.buffer(0) if not p.is_valid else p
        polys = []
        for ring in poly_coords:
            if len(ring) >= 3 and isinstance(ring[0][0], (int, float)):
                p = Polygon(ring)
                if not p.is_valid:
                    p = p.buffer(0)
                if not p.is_empty and p.area > 0:
                    polys.append(p)
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)
    except Exception:
        return None


def _map_camels_lith_to_glim(label: str) -> set[int]:
    s = (label or "").strip().lower()
    if "basic volcanic" in s:
        return {4}
    if "acid volcanic" in s:
        return {2}
    if "intermediate volcanic" in s:
        return {9}
    if "acid plutonic" in s:
        return {1}
    if "basic plutonic" in s:
        return {3}
    if "intermediate plutonic" in s:
        return {8}
    if "metamorphic" in s:
        return {10}
    if "carbonate" in s:
        return {5}
    if "siliciclastic" in s:
        return {13}
    if "mixed sedimentary" in s:
        return {11}
    if "unconsolidated" in s:
        return {14}
    if "evaporite" in s:
        return {6}
    if "pyroclastic" in s:
        return {12}
    return set()


def _agg_stats(grid: Any, mask: np.ndarray, fallback_rc: tuple[int, int] | None = None) -> dict[str, Any]:
    spec = GridSpec()
    if mask.sum() == 0 and fallback_rc is not None:
        r, c = fallback_rc
        r = max(0, min(ROWS - 1, r))
        c = max(0, min(COLS - 1, c))
        mask = np.zeros((ROWS, COLS), dtype=bool)
        mask[r, c] = True

    lith = _mode_code(grid["lith_code"][mask])
    cm = _mode_code(grid["clay_min"][mask])
    aq = _mode_code(grid["aquifer_code"][mask])
    sgfu = _mode_code(grid["sgfu_id"][mask])
    return {
        "n_cells": int(mask.sum()),
        "elev_m": _safe_mean(grid["elev_m"], mask),
        "slope_deg": _safe_mean(grid["slope_deg"], mask),
        "rain_mm": _safe_mean(grid["rain_mm"], mask),
        "jjas_mm": _safe_mean(grid["jjas_mm"], mask),
        "pet_mm": _safe_mean(grid["pet_mm"], mask),
        "aridity": _safe_mean(grid["aridity"], mask),
        "clay_0_5": _safe_mean(grid["clay_0_5"], mask),
        "clay_30_60": _safe_mean(grid["clay_30_60"], mask),
        "sand_0_5": _safe_mean(grid["sand_0_5"], mask),
        "silt_0_5": _safe_mean(grid["silt_0_5"], mask),
        "ph_0_5": _safe_mean(grid["ph_0_5"], mask),
        "soc_0_5": _safe_mean(grid["soc_0_5"], mask),
        "cec_0_5": _safe_mean(grid["cec_0_5"], mask),
        "cec_per_clay": _safe_med(grid["cec_per_clay"], mask),
        "bdod_0_5": _safe_mean(grid["bdod_0_5"], mask),
        "cfvo_0_5": _safe_mean(grid["cfvo_0_5"], mask),
        "pawc_mm_m": _safe_mean(grid["pawc_mm_m"], mask),
        "bdr_cm": _safe_mean(grid["bdr_cm"], mask) if "bdr_cm" in grid.files else None,
        "bdt_m": _safe_mean(grid["bdt_m"], mask) if "bdt_m" in grid.files else None,
        "grace_tws_mm_yr": _safe_mean(grid["grace_tws_mm_yr"], mask) if "grace_tws_mm_yr" in grid.files else None,
        "lith_code": lith,
        "lithology": LITH_NAMES.get(lith, "Unknown"),
        "clay_min_code": cm,
        "clay_mineralogy": CLAY_MIN_NAMES.get(cm, "Unknown"),
        "aquifer_code": aq,
        "aquifer_archetype": AQUIFER_NAMES.get(aq, "Unknown"),
        "sgfu_id": sgfu,
        "sgfu_short": SGFU_BY_ID.get(sgfu, {}).get("short", "Unknown"),
    }


def build_basins_and_validation(grid: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    raw = INDIA_WATER_JS.read_text()
    iws = json.loads(raw.split("window.IWS_DATA=", 1)[1].rstrip(";\n "))
    basins = iws["basins"]
    polys = iws["polys"]
    net = iws["net"]
    spec = GridSpec()

    # Load CAMELS-IND soil & geol tables from read-only zip
    camels_soil: dict[str, dict[str, str]] = {}
    camels_geol: dict[str, dict[str, str]] = {}
    with zipfile.ZipFile(CAMELS_ZIP) as zf:
        for row in csv.DictReader(io.StringIO(zf.read("attributes_csv/camels_ind_soil.csv").decode("utf-8", "replace"))):
            camels_soil[row["gauge_id"].strip().zfill(5)] = row
        for row in csv.DictReader(io.StringIO(zf.read("attributes_csv/camels_ind_geol.csv").decode("utf-8", "replace"))):
            camels_geol[row["gauge_id"].strip().zfill(5)] = row

    out_basins = []
    # For CAMELS cross-validation
    val_pairs: dict[str, list[tuple[float, float]]] = {
        "clay_pct": [], "sand_pct": [], "silt_pct": [], "soc_g_kg": [],
    }
    lith_top1 = 0
    lith_top2 = 0
    lith_n = 0

    for i, b in enumerate(basins):
        lat = float(net["lat"][i])
        lon = float(net["lon"][i])
        geom = _poly_from_iws_coords(polys[i])
        if geom is not None and not geom.is_empty:
            mask = rasterize([(geom, 1)], out_shape=(ROWS, COLS), transform=TRANSFORM_4KM, fill=0, dtype="uint8").astype(bool)
            mask = mask & grid["valid"]
        else:
            mask = np.zeros((ROWS, COLS), dtype=bool)
        rc = spec.lat_lon_to_rc(lat, lon)
        st = _agg_stats(grid, mask, fallback_rc=rc)
        # IndiaWaterSim physical priors
        pawc = st["pawc_mm_m"] or 140.0
        eff_root_m = 1.2 if st["clay_min_code"] == 1 else (0.9 if st["aquifer_code"] in (3, 4) else 1.4)
        hbv_fc_prior = round(min(480.0, max(60.0, pawc * eff_root_m * 1.15)), 1)
        bypass_risk = "High (cracking 2:1 smectite)" if st["clay_min_code"] == 1 else ("Moderate" if (st["clay_0_5"] or 0) >= 35 else "Low")
        rec = {
            "id": str(b["id"]),
            "name": b.get("name", ""),
            "river": b.get("river", ""),
            "macro": b.get("macro", ""),
            "src": b.get("src", ""),
            "area_km2": round(float(net["area"][i]), 1),
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "kge_cal_val": b.get("kgeCalVal"),
            **st,
            "hbv_fc_prior_mm": hbv_fc_prior,
            "bypass_cracking_risk": bypass_risk,
        }
        out_basins.append(rec)

        # Cross-validate against CAMELS-IND v2.2
        gid = str(b["id"]).strip().zfill(5)
        if b.get("src") == "c" and gid in camels_soil:
            cs = camels_soil[gid]
            def _f(val):
                try:
                    x = float(val)
                    return x if np.isfinite(x) else None
                except Exception:
                    return None
            # CAMELS-IND sand/silt/clay fractions are 0-100%; org_carb_top_mean is g/kg or %? Check!
            c_clay = _f(cs.get("clay_frac_top"))
            c_sand = _f(cs.get("sand_frac_top"))
            c_silt = _f(cs.get("silt_frac_top"))
            c_soc = _f(cs.get("org_carb_top_mean"))
            if c_clay is not None and st["clay_0_5"] is not None:
                val_pairs["clay_pct"].append((c_clay, st["clay_0_5"]))
            if c_sand is not None and st["sand_0_5"] is not None:
                val_pairs["sand_pct"].append((c_sand, st["sand_0_5"]))
            if c_silt is not None and st["silt_0_5"] is not None:
                val_pairs["silt_pct"].append((c_silt, st["silt_0_5"]))
            if c_soc is not None and st["soc_0_5"] is not None:
                # CAMELS org_carb_top_mean is typically % (0.3-2.5%) vs SoilGrids g/kg (3-40 g/kg) -> multiply by 10 if median < 5
                val_pairs["soc_g_kg"].append((c_soc, st["soc_0_5"]))

        if b.get("src") == "c" and gid in camels_geol:
            cg = camels_geol[gid]
            g1 = _map_camels_lith_to_glim(cg.get("geol_class_1st", ""))
            g2 = _map_camels_lith_to_glim(cg.get("geol_class_2nd", ""))
            if g1 and st["lith_code"] > 0:
                lith_n += 1
                if st["lith_code"] in g1:
                    lith_top1 += 1
                    lith_top2 += 1
                elif st["lith_code"] in g2:
                    lith_top2 += 1

    # Detect SOC unit ratio automatically (CAMELS HWSD % -> g/kg is ×10)
    soc_raw = np.array(val_pairs["soc_g_kg"])
    if soc_raw.size and np.median(soc_raw[:, 0]) < 4.0 and np.median(soc_raw[:, 1]) > 5.0:
        val_pairs["soc_g_kg"] = [(a * 10.0, b) for a, b in val_pairs["soc_g_kg"]]

    cont_stats = {}
    scatter_sample = {}
    for k, pairs in val_pairs.items():
        if len(pairs) < 20:
            continue
        a = np.array([p[0] for p in pairs], dtype=np.float64)
        b = np.array([p[1] for p in pairs], dtype=np.float64)
        r_val, _ = pearsonr(a, b)
        rho_val, _ = spearmanr(a, b)
        mae = float(np.mean(np.abs(b - a)))
        bias = float(np.mean(b - a))
        cont_stats[k] = {
            "n": int(len(pairs)),
            "pearson_r": round(float(r_val), 3),
            "spearman_rho": round(float(rho_val), 3),
            "mae": round(mae, 2),
            "bias": round(bias, 2),
            "camels_mean": round(float(a.mean()), 2),
            "lithosoil_mean": round(float(b.mean()), 2),
        }
        scatter_sample[k] = [[round(float(x), 1), round(float(y), 1)] for x, y in pairs[:242]]

    val_report = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reference": "CAMELS-IND v2.2 (IIT Roorkee, read-only via GlobalFloodBench)",
        "n_matched": int(len(val_pairs["clay_pct"])),
        "continuous": cont_stats,
        "lithology": {
            "n": lith_n,
            "top1_agreement_pct": round(lith_top1 / max(lith_n, 1) * 100.0, 1),
            "top2_agreement_pct": round(lith_top2 / max(lith_n, 1) * 100.0, 1),
        },
        "scatter": scatter_sample,
        "note": "CAMELS-IND v2.2 derives soil texture from legacy polygon HWSD v1.2 (10 unique clay, 14 unique sand values) vs continuous 1 km SoilGrids v2.0; SOC (HWSD %) scaled x10 to g/kg.",
    }
    return out_basins, val_report


def _load_osm_points(parquet_path: Path) -> np.ndarray:
    """Return Nx2 (lon, lat) centroid array from OSM spine parquet."""
    if not parquet_path.exists():
        return np.zeros((0, 2), dtype=np.float32)
    t = pq.read_table(parquet_path)
    cols = set(t.column_names)
    if "lon" in cols and "lat" in cols:
        return np.column_stack([t["lon"].to_numpy(), t["lat"].to_numpy()]).astype(np.float32)
    if "centroid_lon" in cols and "centroid_lat" in cols:
        return np.column_stack([t["centroid_lon"].to_numpy(), t["centroid_lat"].to_numpy()]).astype(np.float32)
    return np.zeros((0, 2), dtype=np.float32)


def _assign_agrisim_constraint(st: dict[str, Any]) -> tuple[str, str]:
    ph = st["ph_0_5"] or 7.0
    clay = st["clay_0_5"] or 25.0
    soc = st["soc_0_5"] or 10.0
    pawc = st["pawc_mm_m"] or 150.0
    slope = st["slope_deg"] or 0.5
    rain = st["rain_mm"] or 1000.0
    cm = st["clay_min_code"]
    aq = st["aquifer_code"]

    if slope >= 3.5:
        return ("Steep Erosion Slope", "Contour terracing, agroforestry & permanent vegetative cover")
    if ph < 5.7:
        return ("Acidic / Al-P Fixation", "Agricultural lime, rock phosphate & organic-matter buffering")
    if st["lith_code"] == 6 or (rain < 450 and ph >= 7.8):
        return ("Arid / Saline-Sodic Stress", "Drip precision, halotolerant crops & gypsum where sodic")
    if cm == 1 and clay >= 38:
        return ("Swelling Clay / Waterlogging", "Broad-bed furrow drainage, zero-till & pulse/soy rotation")
    if ph >= 7.9 and soc < 10.0:
        return ("Alkaline / Sodic Risk", "Gypsum test, green manuring (dhaincha) & Zn/Fe check")
    if aq == 4 and pawc < 145:
        return ("Low PAWC / Hard-Rock Drought", "Check-dam MAR, mulching, millets/pulses & drip")
    if soc < 8.5:
        return ("Low Organic Carbon", "Residue retention, cover crops & compost/biochar")
    return ("Balanced Alluvial / Moderate", "Precision NPK + micronutrient SHC test & AWD/drip")


def build_districts(grid: Any) -> list[dict[str, Any]]:
    feats = read_shapefile(DATAMEET_DIST_SHP)
    q_pts = _load_osm_points(OSM_QUARRIES_PARQUET)
    f_pts = _load_osm_points(OSM_FORESTS_PARQUET)
    print(f"  OSM points loaded: quarries={len(q_pts)}, forests={len(f_pts)}", flush=True)
    spec = GridSpec()

    out = []
    for attrs, geom in feats:
        dname = str(attrs.get("DISTRICT", "")).strip()
        sname = str(attrs.get("ST_NM", "")).strip()
        cc = int(attrs.get("censuscode", 0) or 0)
        if geom is None or geom.is_empty:
            continue
        cent = geom.representative_point()
        mask = rasterize([(geom, 1)], out_shape=(ROWS, COLS), transform=TRANSFORM_4KM, fill=0, dtype="uint8").astype(bool) & grid["valid"]
        st = _agg_stats(grid, mask, fallback_rc=spec.lat_lon_to_rc(cent.y, cent.x))

        # Fast bbox count + optional prepared polygon refinement for OSM points
        minx, miny, maxx, maxy = geom.bounds
        pg = prep(geom)
        def _cnt(pts: np.ndarray) -> int:
            if len(pts) == 0:
                return 0
            in_bb = (pts[:, 0] >= minx) & (pts[:, 0] <= maxx) & (pts[:, 1] >= miny) & (pts[:, 1] <= maxy)
            cand = pts[in_bb]
            if len(cand) == 0:
                return 0
            return int(sum(1 for lon, lat in cand if pg.contains(Point(float(lon), float(lat)))))

        q_cnt = _cnt(q_pts)
        f_cnt = _cnt(f_pts)
        constraint, intervention = _assign_agrisim_constraint(st)
        out.append({
            "censuscode": cc,
            "district": dname,
            "state": sname,
            "lat": round(float(cent.y), 4),
            "lon": round(float(cent.x), 4),
            "osm_quarries": q_cnt,
            "osm_forests": f_cnt,
            **st,
            "primary_constraint": constraint,
            "agrisim_intervention": intervention,
        })
    return out


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = np.deg2rad(lat1), np.deg2rad(lat2)
    dp = np.deg2rad(lat2 - lat1)
    dl = np.deg2rad(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return float(2 * r * np.arcsin(np.sqrt(a)))


def build_transects(grid: Any) -> list[dict[str, Any]]:
    defs = [
        {
            "id": "western_ghats_catena",
            "title": "Western Ghats Catena: Konkan → Sahyadri → Solapur",
            "subtitle": "Same Deccan basalt, opposite soils: >3,000 mm windward rain creates acidic laterite (pH ~5.3), then 50 km east in the rain shadow the exact same rock flips into alkaline swelling black clay (pH ~7.8).",
            "waypoints": [("Ratnagiri", 16.99, 73.31), ("Mahabaleshwar", 17.92, 73.66), ("Satara", 17.68, 74.00), ("Solapur", 17.66, 75.91)],
        },
        {
            "id": "vidarbha_cg_quadruple",
            "title": "Quadruple Junction: Akola → Chandrapur → Gadchiroli → Raipur → Sambalpur",
            "subtitle": "Crossing Peninsular India's geological mosaic: Deccan Basalt (Vertisols) → Gondwana Rift Sandstone → Bastar Precambrian Craton → Chhattisgarh Purana Limestone-Shale Rice Bowl.",
            "waypoints": [("Akola", 20.70, 77.00), ("Wardha", 20.74, 78.60), ("Chandrapur", 19.96, 79.30), ("Gadchiroli", 20.18, 80.00), ("Raipur", 21.25, 81.63), ("Sambalpur", 21.47, 83.97)],
        },
        {
            "id": "deccan_to_godavari_delta",
            "title": "Craton to Delta: Hyderabad → Warangal → Khammam → Rajahmundry → Kakinada",
            "subtitle": "Dharwar granite red chalka soils cross the Gondwana coal rift and drop suddenly into fertile illitic coastal alluvium of the Godavari delta.",
            "waypoints": [("Hyderabad", 17.39, 78.49), ("Warangal", 17.97, 79.59), ("Khammam", 17.25, 80.15), ("Rajahmundry", 17.00, 81.78), ("Kakinada", 16.99, 82.25)],
        },
        {
            "id": "northeast_triple_province",
            "title": "Northeast Triple-Province: Guwahati → Shillong → Sohra → Silchar → Kohima",
            "subtitle": "Acidic Brahmaputra foreland alluvium climbs onto the uplifted Peninsular Meghalaya shield/karst, drops to Barak valley, then enters steep Tertiary Indo-Burman flysch.",
            "waypoints": [("Guwahati", 26.14, 91.74), ("Shillong", 25.58, 91.89), ("Cherrapunji", 25.27, 91.73), ("Silchar", 24.83, 92.78), ("Kohima", 25.67, 94.11)],
        },
        {
            "id": "west_to_east_plains",
            "title": "Arid West to Humid East: Jaisalmer → Jaipur → Kanpur → Patna → Kolkata",
            "subtitle": "Across the Great Plains, falling aridity transforms coarse calcareous desert sand (pH >8.2, tiny SOC) into silt-clay Gangetic alluvium and humid neutral-to-acidic delta flats.",
            "waypoints": [("Jaisalmer", 26.92, 70.91), ("Jaipur", 26.91, 75.79), ("Kanpur", 26.45, 80.33), ("Patna", 25.59, 85.14), ("Kolkata", 22.57, 88.36)],
        },
    ]

    transects = []
    for d in defs:
        wps = d["waypoints"]
        seg_lens = [_haversine_km(wps[i][1], wps[i][2], wps[i + 1][1], wps[i + 1][2]) for i in range(len(wps) - 1)]
        total_km = sum(seg_lens)
        n_total = 120
        pts = []
        wp_markers = []
        cum = 0.0
        wp_markers.append({"label": wps[0][0], "dist_km": 0.0})
        for i in range(len(wps) - 1):
            n_seg = max(8, int(round(n_total * seg_lens[i] / total_km)))
            lats = np.linspace(wps[i][1], wps[i + 1][1], n_seg, endpoint=(i == len(wps) - 2))
            lons = np.linspace(wps[i][2], wps[i + 1][2], n_seg, endpoint=(i == len(wps) - 2))
            dists = np.linspace(cum, cum + seg_lens[i], n_seg, endpoint=(i == len(wps) - 2))
            for la, lo, dk in zip(lats, lons, dists):
                q = query_master_grid(float(la), float(lo), npz_data=grid)
                if q.get("ok"):
                    pts.append({
                        "dist_km": round(float(dk), 1),
                        "lat": round(float(la), 3),
                        "lon": round(float(lo), 3),
                        "elev_m": q["elevation_m"],
                        "rain_mm": q["annual_rain_mm"],
                        "ph": q["ph"],
                        "clay_pct": q["clay_0_5_pct"],
                        "cec_per_clay": q["cec_per_clay"],
                        "soc_g_kg": q["soc_g_kg"],
                        "pawc_mm_m": q["pawc_mm_m"],
                        "lith_code": q["lith_code"],
                        "lithology": q["lithology"],
                        "sgfu_id": q["sgfu_id"],
                        "sgfu_short": q["sgfu_short"],
                    })
            cum += seg_lens[i]
            wp_markers.append({"label": wps[i + 1][0], "dist_km": round(cum, 1)})
        unique_lith = sorted({p["lith_code"] for p in pts if p["lith_code"] > 0})
        transects.append({
            "id": d["id"],
            "title": d["title"],
            "subtitle": d["subtitle"],
            "total_km": round(total_km, 1),
            "waypoints": wp_markers,
            "unique_lith_codes": unique_lith,
            "points": pts,
        })
        print(f"  transect {d['id']:28s}: {len(pts)} pts, {total_km:.0f} km, {len(unique_lith)} lith classes", flush=True)
    return transects


def main() -> int:
    grid = np.load(MASTER_NPZ)
    try:
        print("[1/3] Building 511 IndiaWaterSim basin crosswalk + CAMELS-IND validation...", flush=True)
        basins, val_report = build_basins_and_validation(grid)
        pd.DataFrame(basins).to_parquet(DERIVED_DIR / "basins_511_lithosoil.parquet", index=False)
        (DERIVED_DIR / "basins_511_lithosoil.json").write_text(json.dumps({"count": len(basins), "basins": basins}, indent=2))
        (DERIVED_DIR / "camels_validation.json").write_text(json.dumps(val_report, indent=2))
        print(f"  CAMELS-IND n={val_report['n_matched']} | lith top1={val_report['lithology']['top1_agreement_pct']}% top2={val_report['lithology']['top2_agreement_pct']}%", flush=True)
        for k, v in val_report["continuous"].items():
            print(f"    {k:10s}: r={v['pearson_r']:+.3f} rho={v['spearman_rho']:+.3f} MAE={v['mae']} bias={v['bias']}", flush=True)

        print("[2/3] Building 641 IndiaAgriSim/DataMeet district crosswalk...", flush=True)
        districts = build_districts(grid)
        pd.DataFrame(districts).to_parquet(DERIVED_DIR / "districts_641_lithosoil.parquet", index=False)
        (DERIVED_DIR / "districts_641_lithosoil.json").write_text(json.dumps({"count": len(districts), "districts": districts}, indent=2))
        print(f"  Districts built: {len(districts)}", flush=True)

        print("[3/3] Building 5 geological–climate–soil transects...", flush=True)
        transects = build_transects(grid)
        (DERIVED_DIR / "transects_lithosoil.json").write_text(json.dumps({"count": len(transects), "transects": transects}, indent=2))
    finally:
        grid.close()
    print("Done!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
