#!/usr/bin/env python3
"""Align DEM, slope, IMD climate, SoilGrids, WRB, GLiM lithology, Clay Mineralogy, Aquifers, and 18 SGFUs onto 0.04° grid."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithosoil.grid import (
    COLS,
    DATAMEET_DIST_SHP,
    DERIVED_DIR,
    DISTRICT_CLIMATE_JSON,
    DISTRICTS_META_JSON,
    GridSpec,
    MASTER_NPZ,
    RAW_DIR,
    ROWS,
    TRANSFORM_4KM,
    compute_slope_deg,
    load_dem_4km,
)
from lithosoil.shp_reader import read_shapefile
from lithosoil.taxonomy import (
    AQUIFER_NAMES,
    CLAY_MIN_NAMES,
    LITH_NAMES,
    SGFU_LIST,
    classify_aquifer_archetype,
    classify_clay_mineralogy,
    classify_sgfu,
)


def _nearest_fill(arr: np.ndarray, mask_valid_src: np.ndarray, target_mask: np.ndarray) -> np.ndarray:
    """Fill missing cells inside target_mask with nearest valid value from mask_valid_src."""
    out = arr.copy()
    if mask_valid_src.sum() == 0:
        return out
    missing = target_mask & (~mask_valid_src)
    if missing.any():
        _dist, idx = distance_transform_edt(~mask_valid_src, return_indices=True)
        out[missing] = arr[idx[0][missing], idx[1][missing]]
    return out


def _read_tif(path: Path) -> np.ndarray:
    with rasterio.open(path) as src:
        arr = src.read(1)
        assert arr.shape == (ROWS, COLS), f"{path} shape {arr.shape} != {(ROWS, COLS)}"
        return arr


def _rasterize_climate(valid_mask: np.ndarray) -> dict[str, np.ndarray]:
    """Rasterize 641-district IMD climatology (rain_mm, jjas_mm, pet_mm, aridity) onto 0.04° grid."""
    feats = read_shapefile(DATAMEET_DIST_SHP)
    dm = json.loads(DISTRICTS_META_JSON.read_text())["districts"]
    dc = json.loads(DISTRICT_CLIMATE_JSON.read_text())["districts"]

    # Index by (censuscode, district.lower(), state.lower()) and fallback by censuscode / name
    clim_by_idx: dict[int, dict[str, float]] = {}
    clim_by_key: dict[tuple[str, str], dict[str, float]] = {}
    clim_by_code: dict[int, dict[str, float]] = {}
    for row in dc:
        cc = int(row.get("censuscode", -1) or -1)
        dname = str(row.get("district", "")).strip().lower()
        sname = str(row.get("state", "")).strip().lower()
        # Use 1996-2025 recent mean or 1951-1980 baseline fallback
        ann = row.get("rain_annual_recent_mean") or row.get("rain_annual_mean_1901_2025") or row.get("annual_mm_mean")
        jjas = row.get("rain_jjas_recent_mean") or row.get("rain_jjas_mean_1901_2025") or row.get("jjas_mm_mean")
        pet = row.get("pet_annual_recent_mean") or row.get("pet_annual_baseline_mean") or row.get("pet_mm_mean")
        # Try nested dict schema if flat keys absent
        if ann is None and isinstance(row.get("recent_1996_2025"), dict):
            ann = row["recent_1996_2025"].get("annual_mm")
            jjas = row["recent_1996_2025"].get("jjas_mm")
            pet = row["recent_1996_2025"].get("pet_mm")
        if ann is None and isinstance(row.get("annual_mm"), dict):
            ann = row["annual_mm"].get("mean_recent") or row["annual_mm"].get("mean")
        if jjas is None and isinstance(row.get("jjas_mm"), dict):
            jjas = row["jjas_mm"].get("mean_recent") or row["jjas_mm"].get("mean")
        if pet is None and isinstance(row.get("pet_mm"), dict):
            pet = row["pet_mm"].get("mean_recent") or row["pet_mm"].get("mean")
        rec = {"ann": ann, "jjas": jjas, "pet": pet}
        clim_by_key[(dname, sname)] = rec
        if cc > 0:
            clim_by_code[cc] = rec

    # Print sample keys if still None so we diagnose immediately
    sample_ok = sum(1 for v in clim_by_key.values() if v["ann"] is not None)
    if sample_ok < 400:
        print(f"  [debug] climate schema sample keys: {list(dc[10].keys())}", flush=True)
        for k, v in dc[10].items():
            if any(t in k.lower() for t in ("rain", "pet", "ann", "jjas", "mean", "arid")):
                print(f"    {k}: {str(v)[:140]}", flush=True)

    # Extract actual numeric metrics robustly
    def _extract_num(d: dict[str, Any], candidates: list[str]) -> float | None:
        for c in candidates:
            v = d.get(c)
            if isinstance(v, (int, float)) and np.isfinite(v):
                return float(v)
        # Nested search in known blocks
        for block in ("recent_1996_2025", "baseline_1951_1980", "summary", "metrics", "climate"):
            sub = d.get(block)
            if isinstance(sub, dict):
                for c in candidates:
                    v = sub.get(c)
                    if isinstance(v, (int, float)) and np.isfinite(v):
                        return float(v)
        return None

    # Build lookup by both order & (name,state)
    dc_records = []
    for row in dc:
        ann = _extract_num(row, ["mean_annual_mm_recent", "annual_mm_recent", "rain_annual_mean", "annual_rain_mm", "annual_mm", "mean_annual_mm"])
        jjas = _extract_num(row, ["mean_jjas_mm_recent", "jjas_mm_recent", "rain_jjas_mean", "jjas_rain_mm", "jjas_mm", "mean_jjas_mm"])
        pet = _extract_num(row, ["mean_pet_mm_recent", "pet_mm_recent", "pet_annual_mean", "pet_mm", "mean_pet_mm", "annual_pet_mm"])
        arid = _extract_num(row, ["aridity_index", "aridity_p_pet", "p_pet"])
        if ann is None and isinstance(row.get("annual_mm"), list) and row["annual_mm"]:
            vals = [x for x in row["annual_mm"][-30:] if isinstance(x, (int, float))]
            ann = float(np.mean(vals)) if vals else None
        if jjas is None and isinstance(row.get("jjas_mm"), list) and row["jjas_mm"]:
            vals = [x for x in row["jjas_mm"][-30:] if isinstance(x, (int, float))]
            jjas = float(np.mean(vals)) if vals else None
        if pet is None and isinstance(row.get("pet_mm"), list) and row["pet_mm"]:
            vals = [x for x in row["pet_mm"][-30:] if isinstance(x, (int, float))]
            pet = float(np.mean(vals)) if vals else None
        dc_records.append({
            "cc": int(row.get("censuscode", -1) or -1),
            "district": str(row.get("district", "")).strip().lower(),
            "state": str(row.get("state", "")).strip().lower(),
            "ann": ann,
            "jjas": jjas,
            "pet": pet,
            "arid": arid,
        })
    rec_by_cc = {r["cc"]: r for r in dc_records if r["cc"] > 0}
    rec_by_key = {(r["district"], r["state"]): r for r in dc_records}

    shapes_ann, shapes_jjas, shapes_pet = [], [], []
    for i, (attrs, geom) in enumerate(feats):
        if geom is None or geom.is_empty:
            continue
        cc = int(attrs.get("censuscode", -1) or -1)
        key = (str(attrs.get("DISTRICT", "")).strip().lower(), str(attrs.get("ST_NM", "")).strip().lower())
        rec = rec_by_cc.get(cc) or rec_by_key.get(key) or (dc_records[i] if i < len(dc_records) else None)
        if not rec:
            continue
        if rec["ann"] is not None:
            shapes_ann.append((geom, rec["ann"]))
        if rec["jjas"] is not None:
            shapes_jjas.append((geom, rec["jjas"]))
        if rec["pet"] is not None:
            shapes_pet.append((geom, rec["pet"]))

    print(f"  climate matched polygons: ann={len(shapes_ann)}, jjas={len(shapes_jjas)}, pet={len(shapes_pet)}", flush=True)

    def _rast(shapes, fallback=np.nan):
        if not shapes:
            return np.full((ROWS, COLS), fallback, dtype=np.float32)
        arr = rasterize(shapes, out_shape=(ROWS, COLS), transform=TRANSFORM_4KM, fill=np.nan, dtype="float32")
        return arr

    rain = _rast(shapes_ann)
    jjas = _rast(shapes_jjas)
    pet = _rast(shapes_pet)
    rain = _nearest_fill(rain, np.isfinite(rain) & (rain > 0), valid_mask)
    jjas = _nearest_fill(jjas, np.isfinite(jjas) & (jjas > 0), valid_mask)
    pet = _nearest_fill(pet, np.isfinite(pet) & (pet > 0), valid_mask)
    # Fallback PET estimate if absent in file
    if not np.isfinite(pet[valid_mask]).any():
        pet[valid_mask] = 1550.0
    aridity = np.where(valid_mask & np.isfinite(rain) & np.isfinite(pet) & (pet > 100.0), rain / pet, np.nan).astype(np.float32)
    rain[~valid_mask] = np.nan
    jjas[~valid_mask] = np.nan
    pet[~valid_mask] = np.nan
    return {"rain_mm": rain, "jjas_mm": jjas, "pet_mm": pet, "aridity": aridity}


def india_mask() -> np.ndarray:
    """Cells whose centre lies inside India. The DEM's own mask also covers sea and neighbouring countries."""
    shapes = [(geom, 1) for _attrs, geom in read_shapefile(DATAMEET_DIST_SHP) if geom is not None and not geom.is_empty]
    return rasterize(shapes, out_shape=(ROWS, COLS), transform=TRANSFORM_4KM, fill=0, dtype="uint8") == 1


def write_summary() -> None:
    """Area share and medians of the 18 SGFUs inside India, from the saved master grid."""
    with np.load(MASTER_NPZ) as z:
        g = {k: z[k] for k in z.files}
    valid, sgfu, lith, clay_min, aquifer = g["valid"], g["sgfu_id"], g["lith_code"], g["clay_min"], g["aquifer_code"]
    elev, slope, cec_per_clay, pawc_mm_m = g["elev_m"], g["slope_deg"], g["cec_per_clay"], g["pawc_mm_m"]
    area_km2 = GridSpec().cell_area_km2().astype(np.float64)
    india = valid & india_mask()
    tex_sum = g["clay_0_5"] + g["sand_0_5"] + g["silt_0_5"]
    vtex = tex_sum[india & np.isfinite(tex_sum)]
    pct_95_105 = float(((vtex >= 95.0) & (vtex <= 105.0)).mean() * 100.0)

    provinces = []
    total_area = float(area_km2[india].sum())
    for s in SGFU_LIST:
        m = india & (sgfu == s["id"])
        n = int(m.sum())
        area = float(area_km2[m].sum())
        if n == 0:
            provinces.append({**s, "cells": 0, "area_km2": 0.0, "area_pct": 0.0, "stats": {}})
            continue
        def med(a):
            vals = a[m]
            vals = vals[np.isfinite(vals)]
            return round(float(np.median(vals)), 2) if vals.size else None
        def iqr(a):
            vals = a[m]
            vals = vals[np.isfinite(vals)]
            if not vals.size:
                return None
            q25, q75 = np.percentile(vals, [25, 75])
            return [round(float(q25), 1), round(float(q75), 1)]
        l_u, l_c = np.unique(lith[m], return_counts=True)
        top_lith = sorted(zip(l_u.tolist(), l_c.tolist()), key=lambda x: -x[1])[:3]
        cm_u, cm_c = np.unique(clay_min[m], return_counts=True)
        dom_cm = int(cm_u[np.argmax(cm_c)])
        aq_u, aq_c = np.unique(aquifer[m], return_counts=True)
        dom_aq = int(aq_u[np.argmax(aq_c)])
        provinces.append({
            **s,
            "cells": n,
            "area_km2": round(area, 0),
            "area_pct": round(area / total_area * 100.0, 2),
            "dominant_clay_min": CLAY_MIN_NAMES.get(dom_cm, "Unknown"),
            "dominant_clay_min_code": dom_cm,
            "dominant_aquifer": AQUIFER_NAMES.get(dom_aq, "Unknown"),
            "top_lithology": [
                {"code": int(k), "name": LITH_NAMES.get(int(k), "?"), "pct": round(c / n * 100.0, 1)}
                for k, c in top_lith
            ],
            "stats": {
                "elev_m": med(elev),
                "slope_deg": med(slope),
                "rain_mm": med(g["rain_mm"]),
                "pet_mm": med(g["pet_mm"]),
                "aridity": med(g["aridity"]),
                "clay_pct": med(g["clay_0_5"]),
                "clay_iqr": iqr(g["clay_0_5"]),
                "sand_pct": med(g["sand_0_5"]),
                "ph": med(g["ph_0_5"]),
                "ph_iqr": iqr(g["ph_0_5"]),
                "soc_g_kg": med(g["soc_0_5"]),
                "cec_cmol_kg": med(g["cec_0_5"]),
                "cec_per_clay": med(cec_per_clay),
                "pawc_mm_m": med(pawc_mm_m),
            },
        })
        print(f"  SGFU {s['id']:2d} {s['short']:22s}: {n:6d} cells ({area/total_area*100:5.2f}%) clay={med(g['clay_0_5'])}% pH={med(g['ph_0_5'])} rain={med(g['rain_mm'])}mm", flush=True)

    summary = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": "Inside India (Survey of India boundary, DataMeet Census 2011 districts). The 4 km grid also covers sea and neighbouring countries; they are not counted here.",
        "valid_cells": int(valid.sum()),
        "india_cells": int(india.sum()),
        "total_area_km2": round(total_area, 0),
        "texture_sum_pct_in_95_105": round(pct_95_105, 2),
        "provinces": provinces,
    }
    (DERIVED_DIR / "sgfu_summary.json").write_text(json.dumps(summary, indent=2))


def main() -> int:
    if "--summary-only" in sys.argv[1:]:  # recompute sgfu_summary.json without rebuilding the grid
        write_summary()
        return 0
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    spec = GridSpec()
    lats = spec.lats()
    lons = spec.lons()

    print("[1/4] Loading DEM 4 km & computing slope...", flush=True)
    elev, valid = load_dem_4km()
    slope = compute_slope_deg(elev, valid)

    print("[2/4] Rasterizing IMD district climate onto 0.04°...", flush=True)
    clim = _rasterize_climate(valid)

    print("[3/4] Loading SoilGrids, WRB, GLiM lithology, HWSD2 SMU...", flush=True)
    sg_dir = RAW_DIR / "soilgrids"
    sg_arrays: dict[str, np.ndarray] = {}
    for key in ["clay_0_5", "clay_30_60", "sand_0_5", "silt_0_5", "ph_0_5", "soc_0_5", "cec_0_5", "bdod_0_5", "cfvo_0_5", "wv0033_0_5", "wv1500_0_5"]:
        arr = _read_tif(sg_dir / f"{key}.tif").astype(np.float32)
        arr = _nearest_fill(arr, np.isfinite(arr) & (arr >= 0), valid)
        arr[~valid] = np.nan
        sg_arrays[key] = arr

    wrb_path = sg_dir / "wrb_most_probable.tif"
    if wrb_path.exists():
        wrb = _read_tif(wrb_path).astype(np.uint8)
        wrb = _nearest_fill(wrb, wrb != 255, valid)
        wrb[~valid] = 255
    else:
        wrb = np.full((ROWS, COLS), 255, dtype=np.uint8)

    lith = _read_tif(RAW_DIR / "lithology_india_4km.tif").astype(np.uint8)
    lith = _nearest_fill(lith, (lith > 0) & (lith < 15), valid)
    lith[~valid] = 0

    hwsd_path = RAW_DIR / "hwsd2_india_4km.tif"
    hwsd_smu = _read_tif(hwsd_path).astype(np.int32) if hwsd_path.exists() else np.zeros((ROWS, COLS), dtype=np.int32)
    hwsd_smu[~valid] = 0

    # v0.2 subsurface & gravity satellite layers
    bdr_path = RAW_DIR / "bdr_depth_india_4km.tif"
    bdr_cm = _read_tif(bdr_path).astype(np.float32) if bdr_path.exists() else np.full((ROWS, COLS), np.nan, dtype=np.float32)
    bdr_cm = _nearest_fill(bdr_cm, np.isfinite(bdr_cm) & (bdr_cm >= 0), valid)
    bdr_cm[~valid] = np.nan

    bdt_path = RAW_DIR / "bdt_regolith_india_4km.tif"
    bdt_m = _read_tif(bdt_path).astype(np.float32) if bdt_path.exists() else np.full((ROWS, COLS), np.nan, dtype=np.float32)
    bdt_m = _nearest_fill(bdt_m, np.isfinite(bdt_m) & (bdt_m >= 0), valid)
    bdt_m[~valid] = np.nan

    grace_path = RAW_DIR / "grace_tws_india_4km.tif"
    grace_tws_mm_yr = _read_tif(grace_path).astype(np.float32) if grace_path.exists() else np.full((ROWS, COLS), np.nan, dtype=np.float32)
    grace_tws_mm_yr = _nearest_fill(grace_tws_mm_yr, np.isfinite(grace_tws_mm_yr), valid)
    grace_tws_mm_yr[~valid] = np.nan

    # Derived biophysical metrics
    # SOC-corrected mineral clay activity proxy: subtract humus CEC (~0.25 cmol(+)/g C) before dividing by clay fraction
    pawc_mm_m = np.where(valid, np.clip(sg_arrays["wv0033_0_5"] - sg_arrays["wv1500_0_5"], 0.0, 400.0), np.nan).astype(np.float32)
    clay_sub_ratio = np.where(valid, np.clip(sg_arrays["clay_30_60"] / np.maximum(sg_arrays["clay_0_5"], 1.0), 0.2, 4.0), np.nan).astype(np.float32)
    cec_mineral = np.maximum(0.0, sg_arrays["cec_0_5"] - 0.25 * sg_arrays["soc_0_5"])
    cec_per_clay = np.where(valid, np.clip(cec_mineral / np.maximum(sg_arrays["clay_0_5"] / 100.0, 0.05), 0.0, 140.0), np.nan).astype(np.float32)

    print("[4/4] Classifying Clay Mineralogy, Aquifers, and 18 SGFUs...", flush=True)
    clay_min = classify_clay_mineralogy(
        sg_arrays["clay_0_5"], sg_arrays["sand_0_5"], sg_arrays["ph_0_5"], cec_per_clay, sg_arrays["cfvo_0_5"], lith, valid
    )
    aquifer = classify_aquifer_archetype(lith, elev, slope, clim["aridity"], sg_arrays["sand_0_5"], lons, valid)
    sgfu = classify_sgfu(
        lith=lith,
        clay_min=clay_min,
        clay=sg_arrays["clay_0_5"],
        sand=sg_arrays["sand_0_5"],
        ph=sg_arrays["ph_0_5"],
        soc=sg_arrays["soc_0_5"],
        elev=elev,
        slope=slope,
        rain=clim["rain_mm"],
        aridity=clim["aridity"],
        lats=lats,
        lons=lons,
        valid=valid,
    )

    np.savez_compressed(
        MASTER_NPZ,
        valid=valid,
        elev_m=elev,
        slope_deg=slope,
        rain_mm=clim["rain_mm"],
        jjas_mm=clim["jjas_mm"],
        pet_mm=clim["pet_mm"],
        aridity=clim["aridity"],
        lith_code=lith,
        wrb_code=wrb,
        hwsd_smu=hwsd_smu,
        bdr_cm=bdr_cm,
        bdt_m=bdt_m,
        grace_tws_mm_yr=grace_tws_mm_yr,
        pawc_mm_m=pawc_mm_m,
        clay_sub_ratio=clay_sub_ratio,
        cec_per_clay=cec_per_clay,
        clay_min=clay_min,
        aquifer_code=aquifer,
        sgfu_id=sgfu,
        **sg_arrays,
    )

    # Summarize texture sum check
    tex_sum = sg_arrays["clay_0_5"] + sg_arrays["sand_0_5"] + sg_arrays["silt_0_5"]
    vtex = tex_sum[valid & np.isfinite(tex_sum)]
    pct_95_105 = float(((vtex >= 95.0) & (vtex <= 105.0)).mean() * 100.0)
    print(f"  Texture sum check: median={float(np.median(vtex)):.2f}% | in [95,105]={pct_95_105:.2f}%", flush=True)

    write_summary()
    print(f"Done! Saved {MASTER_NPZ.name} ({MASTER_NPZ.stat().st_size/1e6:.2f} MB) and sgfu_summary.json", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
