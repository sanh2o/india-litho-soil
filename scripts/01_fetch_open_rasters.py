#!/usr/bin/env python3
"""Fetch and clip open global SoilGrids v2.0 (1 km + WRB), USGS/GLiM (250 m), and FAO HWSD v2.0 (1 km) to India."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import from_bounds

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithosoil.grid import COLS, DERIVED_DIR, LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, RAW_DIR, ROWS, TRANSFORM_4KM
from lithosoil.registry import write_source_registry

UA = "IndiaLithoSoil/0.1 (research open-data aggregator)"

SOILGRIDS_LAYERS = [
    ("clay_0_5", "clay", "0-5cm", 10.0),
    ("clay_30_60", "clay", "30-60cm", 10.0),
    ("sand_0_5", "sand", "0-5cm", 10.0),
    ("silt_0_5", "silt", "0-5cm", 10.0),
    ("ph_0_5", "phh2o", "0-5cm", 10.0),
    ("soc_0_5", "soc", "0-5cm", 10.0),
    ("cec_0_5", "cec", "0-5cm", 10.0),
    ("bdod_0_5", "bdod", "0-5cm", 100.0),
    ("cfvo_0_5", "cfvo", "0-5cm", 10.0),
    ("wv0033_0_5", "wv0033", "0-5cm", 1.0),
    ("wv1500_0_5", "wv1500", "0-5cm", 1.0),
]

GLIM_URL = "https://zenodo.org/api/records/1464846/files/dtm_lithology_usgs.ecotapestry_c_250m_s0..0cm_2014_v1.0.tif/content"
GLIM_CSV_URL = "https://zenodo.org/api/records/1464846/files/dtm_lithology_usgs.ecotapestry_c_250m_s0..0cm_2014_v1.0.tif.csv/content"
HWSD2_RASTER_URL = "https://s3.eu-west-1.amazonaws.com/data.gaezdev.aws.fao.org/HWSD/HWSD2_RASTER.zip"
HWSD2_DB_URL = "https://s3.eu-west-1.amazonaws.com/data.gaezdev.aws.fao.org/HWSD/HWSD2_DB.zip"
WRB_URL = "https://files.isric.org/soilgrids/latest/data/wrb/MostProbable.vrt"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def densified_src_bounds(src_crs, pad_frac: float = 0.02) -> tuple[float, float, float, float]:
    """Transform densified India lat/lon rectangle edges into src_crs to avoid homolosine distortion clipping."""
    tf = Transformer.from_crs("EPSG:4326", src_crs, always_xy=True)
    n = 60
    xs_ring = np.concatenate([
        np.linspace(LON_MIN, LON_MAX, n),
        np.full(n, LON_MAX),
        np.linspace(LON_MAX, LON_MIN, n),
        np.full(n, LON_MIN),
    ])
    ys_ring = np.concatenate([
        np.full(n, LAT_MIN),
        np.linspace(LAT_MIN, LAT_MAX, n),
        np.full(n, LAT_MAX),
        np.linspace(LAT_MAX, LAT_MIN, n),
    ])
    px, py = tf.transform(xs_ring, ys_ring)
    px = px[np.isfinite(px)]
    py = py[np.isfinite(py)]
    xmin, xmax = float(px.min()), float(px.max())
    ymin, ymax = float(py.min()), float(py.max())
    dx = (xmax - xmin) * pad_frac
    dy = (ymax - ymin) * pad_frac
    return (xmin - dx, ymin - dy, xmax + dx, ymax + dy)


def fetch_soilgrids_layer(key: str, prop: str, depth: str, scale_div: float, out_tif: Path) -> dict[str, Any]:
    if out_tif.exists() and out_tif.stat().st_size > 10000:
        return {"key": key, "status": "cached", "file": out_tif.name, "sha256": sha256_file(out_tif)}

    candidates = [
        ("1000m", f"/vsicurl/https://files.isric.org/soilgrids/latest/data_aggregated/1000m/{prop}/{prop}_{depth}_mean_1000.tif"),
        ("5000m", f"/vsicurl/https://files.isric.org/soilgrids/latest/data_aggregated/5000m/{prop}/{prop}_{depth}_mean_5000.tif"),
    ]
    last_err = None
    for res_label, url in candidates:
        try:
            with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.vrt", GDAL_HTTP_TIMEOUT="30"):
                with rasterio.open(url) as src:
                    bminx, bminy, bmaxx, bmaxy = densified_src_bounds(src.crs)
                    bminx = max(bminx, src.bounds.left)
                    bminy = max(bminy, src.bounds.bottom)
                    bmaxx = min(bmaxx, src.bounds.right)
                    bmaxy = min(bmaxy, src.bounds.top)
                    win = from_bounds(bminx, bminy, bmaxx, bmaxy, transform=src.transform).round_offsets().round_lengths()
                    data = src.read(1, window=win)
                    win_tf = src.window_transform(win)
                    src_nodata = src.nodata if src.nodata is not None else -32768

                    dst = np.full((ROWS, COLS), np.nan, dtype=np.float32)
                    reproject(
                        source=data.astype(np.float32),
                        destination=dst,
                        src_transform=win_tf,
                        src_crs=src.crs,
                        src_nodata=float(src_nodata),
                        dst_transform=TRANSFORM_4KM,
                        dst_crs="EPSG:4326",
                        dst_nodata=np.nan,
                        resampling=Resampling.bilinear,
                    )
                    dst = dst / np.float32(scale_div)
                    valid_n = int(np.isfinite(dst).sum())
                    p5, p50, p95 = np.nanpercentile(dst, [5, 50, 95])
                    profile = {
                        "driver": "GTiff",
                        "height": ROWS,
                        "width": COLS,
                        "count": 1,
                        "dtype": "float32",
                        "crs": "EPSG:4326",
                        "transform": TRANSFORM_4KM,
                        "nodata": float("nan"),
                        "compress": "lzw",
                        "predictor": 2,
                    }
                    tmp = out_tif.with_suffix(".tmp.tif")
                    with rasterio.open(tmp, "w", **profile) as writer:
                        writer.write(dst, 1)
                    tmp.replace(out_tif)
                    return {
                        "key": key,
                        "status": "fetched",
                        "source_res": res_label,
                        "file": out_tif.name,
                        "bytes": out_tif.stat().st_size,
                        "valid_cells": valid_n,
                        "p5": round(float(p5), 3),
                        "p50": round(float(p50), 3),
                        "p95": round(float(p95), 3),
                        "sha256": sha256_file(out_tif),
                    }
        except Exception as exc:
            last_err = f"{res_label}: {exc}"
            print(f"  [warn] {key} {last_err}", flush=True)
    raise RuntimeError(f"Failed SoilGrids layer {key}: {last_err}")


def fetch_wrb(out_tif: Path) -> dict[str, Any]:
    if out_tif.exists() and out_tif.stat().st_size > 10000:
        return {"status": "cached", "file": out_tif.name, "sha256": sha256_file(out_tif)}
    try:
        with rasterio.Env(
            GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
            CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.vrt",
            GDAL_HTTP_TIMEOUT="30",
        ):
            with rasterio.open(f"/vsicurl/{WRB_URL}") as src:
                bminx, bminy, bmaxx, bmaxy = densified_src_bounds(src.crs)
                bminx = max(bminx, src.bounds.left)
                bminy = max(bminy, src.bounds.bottom)
                bmaxx = min(bmaxx, src.bounds.right)
                bmaxy = min(bmaxy, src.bounds.top)
                win = from_bounds(bminx, bminy, bmaxx, bmaxy, transform=src.transform).round_offsets().round_lengths()
                # Read at coarser out_shape for speed since MostProbable.vrt points to 250m COGs!
                out_h = 1000
                out_w = max(1, int(round(out_h * (win.width / max(win.height, 1)))))
                data = src.read(1, window=win, out_shape=(out_h, out_w), resampling=Resampling.nearest)
                win_tf = src.window_transform(win) * rasterio.Affine.scale(win.width / out_w, win.height / out_h)
                dst = np.full((ROWS, COLS), 255, dtype=np.uint8)
                reproject(
                    source=data.astype(np.uint8),
                    destination=dst,
                    src_transform=win_tf,
                    src_crs=src.crs,
                    src_nodata=255,
                    dst_transform=TRANSFORM_4KM,
                    dst_crs="EPSG:4326",
                    dst_nodata=255,
                    resampling=Resampling.nearest,
                )
                profile = {
                    "driver": "GTiff",
                    "height": ROWS,
                    "width": COLS,
                    "count": 1,
                    "dtype": "uint8",
                    "crs": "EPSG:4326",
                    "transform": TRANSFORM_4KM,
                    "nodata": 255,
                    "compress": "lzw",
                }
                tmp = out_tif.with_suffix(".tmp.tif")
                with rasterio.open(tmp, "w", **profile) as writer:
                    writer.write(dst, 1)
                tmp.replace(out_tif)
                uniq, cnts = np.unique(dst[dst != 255], return_counts=True)
                top = sorted(zip(uniq.tolist(), cnts.tolist()), key=lambda x: -x[1])[:8]
                return {"status": "fetched", "file": out_tif.name, "bytes": out_tif.stat().st_size, "top_codes": top, "sha256": sha256_file(out_tif)}
    except Exception as exc:
        print(f"  [warn] WRB fetch failed: {exc}", flush=True)
        return {"status": "unavailable", "error": str(exc)}


def download_file(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out, length=1 << 20)


def fetch_glim_250m(out_4km: Path, out_250m: Path, out_legend: Path) -> dict[str, Any]:
    if not out_legend.exists():
        download_file(GLIM_CSV_URL, out_legend)
    if out_4km.exists() and out_4km.stat().st_size > 10000:
        return {"status": "cached", "file": out_4km.name, "sha256": sha256_file(out_4km)}

    def _clip_from_src(src) -> dict[str, Any]:
        bminx, bminy, bmaxx, bmaxy = densified_src_bounds(src.crs)
        bminx = max(bminx, src.bounds.left)
        bminy = max(bminy, src.bounds.bottom)
        bmaxx = min(bmaxx, src.bounds.right)
        bmaxy = min(bmaxy, src.bounds.top)
        win = from_bounds(bminx, bminy, bmaxx, bmaxy, transform=src.transform).round_offsets().round_lengths()
        data = src.read(1, window=win)
        win_tf = src.window_transform(win)
        # Save clipped native-res India GeoTIFF (compact uint8 LZW)
        nodata_val = int(src.nodata) if src.nodata is not None else 0
        profile_250 = {
            "driver": "GTiff",
            "height": data.shape[0],
            "width": data.shape[1],
            "count": 1,
            "dtype": data.dtype,
            "crs": src.crs,
            "transform": win_tf,
            "nodata": nodata_val,
            "compress": "lzw",
        }
        tmp250 = out_250m.with_suffix(".tmp.tif")
        with rasterio.open(tmp250, "w", **profile_250) as w:
            w.write(data, 1)
        tmp250.replace(out_250m)

        # Reproject mode -> 4km EPSG:4326
        dst = np.zeros((ROWS, COLS), dtype=np.uint8)
        reproject(
            source=data.astype(np.uint8),
            destination=dst,
            src_transform=win_tf,
            src_crs=src.crs,
            src_nodata=nodata_val,
            dst_transform=TRANSFORM_4KM,
            dst_crs="EPSG:4326",
            dst_nodata=0,
            resampling=Resampling.mode,
        )
        profile_4k = {
            "driver": "GTiff",
            "height": ROWS,
            "width": COLS,
            "count": 1,
            "dtype": "uint8",
            "crs": "EPSG:4326",
            "transform": TRANSFORM_4KM,
            "nodata": 0,
            "compress": "lzw",
        }
        tmp4k = out_4km.with_suffix(".tmp.tif")
        with rasterio.open(tmp4k, "w", **profile_4k) as w:
            w.write(dst, 1)
        tmp4k.replace(out_4km)
        uniq, cnts = np.unique(dst[dst > 0], return_counts=True)
        top = sorted(zip(uniq.tolist(), cnts.tolist()), key=lambda x: -x[1])[:10]
        return {
            "status": "fetched",
            "file": out_4km.name,
            "file_250m": out_250m.name,
            "bytes_4km": out_4km.stat().st_size,
            "bytes_250m": out_250m.stat().st_size,
            "top_codes": top,
            "sha256": sha256_file(out_4km),
        }

    # Try /vsicurl/ first
    try:
        print("  trying GLiM /vsicurl/ ...", flush=True)
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="30"):
            with rasterio.open(f"/vsicurl/{GLIM_URL}") as src:
                return _clip_from_src(src)
    except Exception as exc:
        print(f"  [info] GLiM /vsicurl/ fell back to temp download: {exc}", flush=True)

    with tempfile.TemporaryDirectory(prefix="lithosoil_glim_") as td:
        tmp_zip = Path(td) / "glim_250m.tif"
        download_file(GLIM_URL, tmp_zip)
        print(f"  downloaded GLiM global tif ({tmp_zip.stat().st_size/1e6:.1f} MB), clipping to India...", flush=True)
        with rasterio.open(tmp_zip) as src:
            res = _clip_from_src(src)
    return res


def fetch_hwsd2(out_tif: Path, out_db_json: Path) -> dict[str, Any]:
    if out_tif.exists() and out_tif.stat().st_size > 10000:
        return {"status": "cached", "file": out_tif.name, "sha256": sha256_file(out_tif)}

    info: dict[str, Any] = {"status": "fetched"}
    with tempfile.TemporaryDirectory(prefix="lithosoil_hwsd_") as td:
        td_path = Path(td)
        rz = td_path / "HWSD2_RASTER.zip"
        download_file(HWSD2_RASTER_URL, rz)
        with zipfile.ZipFile(rz) as zf:
            names = zf.namelist()
            zf.extractall(td_path)
        raster_candidates = [td_path / n for n in names if n.lower().endswith((".bil", ".tif", ".tiff"))]
        if not raster_candidates:
            raise RuntimeError(f"No raster found in HWSD2_RASTER.zip: {names}")
        src_raster = raster_candidates[0]
        with rasterio.open(src_raster) as src:
            bminx, bminy, bmaxx, bmaxy = densified_src_bounds(src.crs)
            bminx = max(bminx, src.bounds.left)
            bminy = max(bminy, src.bounds.bottom)
            bmaxx = min(bmaxx, src.bounds.right)
            bmaxy = min(bmaxy, src.bounds.top)
            win = from_bounds(bminx, bminy, bmaxx, bmaxy, transform=src.transform).round_offsets().round_lengths()
            data = src.read(1, window=win)
            win_tf = src.window_transform(win)
            dst = np.zeros((ROWS, COLS), dtype=np.int32)
            reproject(
                source=data.astype(np.int32),
                destination=dst,
                src_transform=win_tf,
                src_crs=src.crs,
                src_nodata=int(src.nodata) if src.nodata is not None else 0,
                dst_transform=TRANSFORM_4KM,
                dst_crs="EPSG:4326",
                dst_nodata=0,
                resampling=Resampling.nearest,
            )
            profile = {
                "driver": "GTiff",
                "height": ROWS,
                "width": COLS,
                "count": 1,
                "dtype": "int32",
                "crs": "EPSG:4326",
                "transform": TRANSFORM_4KM,
                "nodata": 0,
                "compress": "lzw",
            }
            tmp = out_tif.with_suffix(".tmp.tif")
            with rasterio.open(tmp, "w", **profile) as w:
                w.write(dst, 1)
            tmp.replace(out_tif)
            india_smus = set(np.unique(dst[dst > 0]).tolist())
            info["file"] = out_tif.name
            info["bytes"] = out_tif.stat().st_size
            info["unique_india_smus"] = len(india_smus)
            info["sha256"] = sha256_file(out_tif)

        # Inspect & parse HWSD2_DB.zip
        dz = td_path / "HWSD2_DB.zip"
        download_file(HWSD2_DB_URL, dz)
        with zipfile.ZipFile(dz) as zf:
            db_names = zf.namelist()
            zf.extractall(td_path)
        info["db_files"] = db_names
        sqlite_files = [td_path / n for n in db_names if n.lower().endswith((".sqlite", ".db"))]
        if sqlite_files:
            con = sqlite3.connect(str(sqlite_files[0]))
            try:
                cur = con.cursor()
                tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                info["sqlite_tables"] = tables
                # Try extracting SMU summary for India SMUs
                if "HWSD2_SMU" in tables:
                    cols = [r[1] for r in cur.execute("PRAGMA table_info(HWSD2_SMU)").fetchall()]
                    info["smu_cols"] = cols
                    rows = cur.execute("SELECT * FROM HWSD2_SMU").fetchall()
                    smu_map = {}
                    id_idx = cols.index("HWSD2_SMU_ID") if "HWSD2_SMU_ID" in cols else 0
                    for row in rows:
                        sid = int(row[id_idx])
                        if sid in india_smus:
                            smu_map[str(sid)] = dict(zip(cols, row))
                    # Top layer properties from HWSD2_LAYERS if present
                    layer_map = {}
                    if "HWSD2_LAYERS" in tables:
                        lcols = [r[1] for r in cur.execute("PRAGMA table_info(HWSD2_LAYERS)").fetchall()]
                        info["layer_cols"] = lcols
                        l_id = lcols.index("HWSD2_SMU_ID") if "HWSD2_SMU_ID" in lcols else 0
                        l_layer = lcols.index("LAYER") if "LAYER" in lcols else None
                        l_seq = lcols.index("SEQUENCE") if "SEQUENCE" in lcols else None
                        for row in cur.execute("SELECT * FROM HWSD2_LAYERS").fetchall():
                            sid = int(row[l_id])
                            if sid not in india_smus:
                                continue
                            if l_seq is not None and row[l_seq] != 1:
                                continue
                            if l_layer is not None and str(row[l_layer]) not in ("D1", "1"):
                                continue
                            layer_map[str(sid)] = {
                                k: row[i]
                                for i, k in enumerate(lcols)
                                if k in ("ROOT_DEPTH", "AWC", "COARSE", "SAND", "SILT", "CLAY", "PH_WATER", "ORG_CARBON", "CEC_SOIL", "CEC_CLAY", "TEB", "BSAT", "GYPSUM", "TCARBON_EQ", "ELEC_COND", "ESP", "BULK", "WRB4")
                            }
                    out_db_json.write_text(json.dumps({"smu_count": len(smu_map), "smu": smu_map, "layer_d1": layer_map}, indent=0))
                    info["db_parsed"] = True
                    info["db_matched_smus"] = len(smu_map)
                    info["db_d1_layers"] = len(layer_map)
            finally:
                con.close()
        else:
            info["db_parsed"] = False
            info["db_note"] = f"No sqlite file in HWSD2_DB.zip (contains: {db_names}); raster SMU IDs clipped and retained."
    return info


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    sg_dir = RAW_DIR / "soilgrids"
    sg_dir.mkdir(exist_ok=True)

    print("[1/3] Fetching ISRIC SoilGrids v2.0 (1 km COGs -> 0.04° India)...", flush=True)
    sg_results = {}
    for key, prop, depth, sdiv in SOILGRIDS_LAYERS:
        res = fetch_soilgrids_layer(key, prop, depth, sdiv, sg_dir / f"{key}.tif")
        sg_results[key] = res
        print(f"  {key:12s}: {res['status']} p50={res.get('p50')} valid={res.get('valid_cells')}", flush=True)

    print("[1b] Fetching SoilGrids WRB MostProbable...", flush=True)
    wrb_res = fetch_wrb(sg_dir / "wrb_most_probable.tif")
    print(f"  wrb         : {wrb_res['status']} top={wrb_res.get('top_codes', '')}", flush=True)

    print("[2/3] Fetching USGS EcoTapestry / GLiM 250 m Lithology...", flush=True)
    glim_res = fetch_glim_250m(
        RAW_DIR / "lithology_india_4km.tif",
        RAW_DIR / "lithology_india_250m.tif",
        RAW_DIR / "lithology_legend.csv",
    )
    print(f"  glim        : {glim_res['status']} bytes_250m={glim_res.get('bytes_250m')} top={glim_res.get('top_codes', '')}", flush=True)

    print("[3/3] Fetching FAO HWSD v2.0 (1 km raster + DB)...", flush=True)
    hwsd_res = fetch_hwsd2(RAW_DIR / "hwsd2_india_4km.tif", RAW_DIR / "hwsd2_india_db.json")
    print(f"  hwsd2       : {hwsd_res['status']} smus={hwsd_res.get('unique_india_smus')} db_parsed={hwsd_res.get('db_parsed')}", flush=True)

    manifest = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bounds_epsg4326": [LON_MIN, LAT_MIN, LON_MAX, LAT_MAX],
        "grid_shape": [ROWS, COLS],
        "soilgrids": sg_results,
        "soilgrids_wrb": wrb_res,
        "glim": glim_res,
        "hwsd2": hwsd_res,
        "soilgrids_status": "ingested",
        "glim_status": "ingested",
        "hwsd2_status": "ingested" if hwsd_res.get("db_parsed") else "raster_ingested_db_pending",
    }
    (RAW_DIR / "MANIFEST.json").write_text(json.dumps(manifest, indent=2))
    write_source_registry(DERIVED_DIR / "source_registry.json", manifest)
    print("Done! Wrote MANIFEST.json and source_registry.json", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
