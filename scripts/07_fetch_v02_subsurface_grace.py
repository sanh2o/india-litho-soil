#!/usr/bin/env python3
"""Phase 2 (v0.2): Fetch SoilGrids 1 km Bedrock/Regolith Depth (BDRICM/BDTICM) + GRACE/GRACE-FO TWS trend."""

from __future__ import annotations

import json
import shutil
import sys
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import from_bounds
from scipy.interpolate import RegularGridInterpolator
from scipy.io import netcdf_file

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithosoil.grid import COLS, DERIVED_DIR, LAT_MAX, LAT_MIN, LON_MAX, LON_MIN, RAW_DIR, ROWS, TRANSFORM_4KM, GridSpec

UA = "IndiaLithoSoil/0.2"
BDR_URL = "https://files.isric.org/soilgrids/former/2017-03-10/aggregated/1km/BDRICM_M_1km_ll.tif"
BDT_URL = "https://files.isric.org/soilgrids/former/2017-03-10/aggregated/1km/BDTICM_M_1km_ll.tif"
GRACE_URL = "https://zenodo.org/api/records/18588536/files/GRACE_GRACE-FO_mean_field_trend.nc/content"


def _save_tif(arr: np.ndarray, path: Path, nodata: float = float("nan")) -> None:
    profile = {
        "driver": "GTiff", "height": ROWS, "width": COLS, "count": 1, "dtype": "float32",
        "crs": "EPSG:4326", "transform": TRANSFORM_4KM, "nodata": nodata, "compress": "lzw",
    }
    tmp = path.with_suffix(".tmp.tif")
    with rasterio.open(tmp, "w", **profile) as w:
        w.write(arr.astype(np.float32), 1)
    tmp.replace(path)


def fetch_soilgrids_depth(url: str, out_tif: Path, scale_div: float = 1.0, max_valid: float = 50000.0) -> dict[str, Any]:
    if out_tif.exists() and out_tif.stat().st_size > 10000:
        with rasterio.open(out_tif) as src:
            a = src.read(1)
        return {"status": "cached", "p50": round(float(np.nanmedian(a)), 2)}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="30"):
        with rasterio.open(f"/vsicurl/{url}") as src:
            win = from_bounds(LON_MIN, LAT_MIN, LON_MAX, LAT_MAX, transform=src.transform).round_offsets().round_lengths()
            data = src.read(1, window=win)
            win_tf = src.window_transform(win)
            nodata = float(src.nodata) if src.nodata is not None else -32768.0
            dst = np.full((ROWS, COLS), np.nan, dtype=np.float32)
            reproject(
                source=data.astype(np.float32), destination=dst,
                src_transform=win_tf, src_crs=src.crs, src_nodata=nodata,
                dst_transform=TRANSFORM_4KM, dst_crs="EPSG:4326", dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
            dst = np.where((dst >= 0) & (dst <= max_valid), dst / np.float32(scale_div), np.nan)
            _save_tif(dst, out_tif)
            p5, p50, p95 = np.nanpercentile(dst, [5, 50, 95])
            return {"status": "fetched", "bytes": out_tif.stat().st_size, "p5": round(float(p5), 2), "p50": round(float(p50), 2), "p95": round(float(p95), 2)}


def fetch_grace_trend(nc_path: Path, out_tif: Path) -> dict[str, Any]:
    if not nc_path.exists() or nc_path.stat().st_size < 10000:
        req = urllib.request.Request(GRACE_URL, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as resp, nc_path.open("wb") as f:
            shutil.copyfileobj(resp, f, length=1 << 20)

    # Try scipy netcdf3 first, else rasterio subdatasets
    grid_lat = None
    grid_lon = None
    arr = None
    var_info = ""
    try:
        with netcdf_file(str(nc_path), "r") as nf:
            print("  GRACE NC3 vars:", list(nf.variables.keys()), flush=True)
            lat_k = next(k for k in nf.variables if "lat" in k.lower())
            lon_k = next(k for k in nf.variables if "lon" in k.lower())
            data_k = next(k for k in nf.variables if k not in (lat_k, lon_k, "time", "crs") and nf.variables[k].data.ndim >= 2)
            grid_lat = np.array(nf.variables[lat_k].data, dtype=np.float64)
            grid_lon = np.array(nf.variables[lon_k].data, dtype=np.float64)
            raw_v = nf.variables[data_k]
            arr = np.array(raw_v.data, dtype=np.float64)
            units = getattr(raw_v, "units", b"")
            if isinstance(units, bytes):
                units = units.decode("utf-8", "replace")
            var_info = f"{data_k} units={units} shape={arr.shape}"
    except Exception as exc:
        print(f"  NC3 reader skipped ({exc}); trying rasterio...", flush=True)
        with rasterio.open(str(nc_path)) as src:
            sds = src.subdatasets
            print("  rasterio subdatasets:", sds[:6], flush=True)
            target = sds[0] if sds else str(nc_path)
            with rasterio.open(target) as s2:
                print("  meta:", s2.crs, s2.shape, s2.bounds, s2.tags(), flush=True)
                data = s2.read(1).astype(np.float64)
                nd = s2.nodata
                if nd is not None:
                    data[data == nd] = np.nan
                # Determine unit scaling from tags/magnitude
                tags = s2.tags()
                var_info = f"{target} tags={str(tags)[:180]} shape={data.shape}"
                dst = np.full((ROWS, COLS), np.nan, dtype=np.float32)
                # Normalize 0..360 -> -180..180 if needed
                tf = s2.transform
                if s2.bounds.right > 181.0:
                    half = data.shape[1] // 2
                    data = np.roll(data, half, axis=1)
                    tf = rasterio.transform.from_bounds(-180.0, s2.bounds.bottom, 180.0, s2.bounds.top, data.shape[1], data.shape[0])
                reproject(
                    source=data.astype(np.float32), destination=dst,
                    src_transform=tf, src_crs="EPSG:4326", src_nodata=np.nan,
                    dst_transform=TRANSFORM_4KM, dst_crs="EPSG:4326", dst_nodata=np.nan,
                    resampling=Resampling.bilinear,
                )
                # Heuristic inspect scale (cm/yr vs mm/yr vs m/yr)
                med_abs = float(np.nanmedian(np.abs(dst)))
                scale = 10.0 if (0.05 < med_abs < 5.0) else (1000.0 if med_abs <= 0.05 else 1.0)
                if "mm" in str(tags).lower():
                    scale = 1.0
                elif "cm" in str(tags).lower():
                    scale = 10.0
                dst = dst * np.float32(scale)
                _save_tif(dst, out_tif)
                p5, p50, p95 = np.nanpercentile(dst, [5, 50, 95])
                return {"status": "fetched", "var": var_info, "scale_applied": scale, "p5": round(float(p5), 2), "p50": round(float(p50), 2), "p95": round(float(p95), 2)}

    if arr.ndim == 3:
        arr = arr[0]
    arr = np.where(np.abs(arr) > 1e6, np.nan, arr)
    # Sort lat ascending & wrap lon to [-180, 180]
    if grid_lon.max() > 181.0:
        grid_lon = ((grid_lon + 180.0) % 360.0) - 180.0
        order_x = np.argsort(grid_lon)
        grid_lon = grid_lon[order_x]
        arr = arr[:, order_x]
    if grid_lat[0] > grid_lat[-1]:
        grid_lat = grid_lat[::-1]
        arr = arr[::-1, :]
    interp = RegularGridInterpolator((grid_lat, grid_lon), arr, bounds_error=False, fill_value=np.nan)
    spec = GridSpec()
    ll, lo = np.meshgrid(spec.lats(), spec.lons(), indexing="ij")
    dst = interp(np.stack([ll, lo], axis=-1)).astype(np.float32)
    # Unit conversion to mm/yr
    u_lo = var_info.lower()
    if "cm" in u_lo:
        scale = 10.0
    elif "m/y" in u_lo or "m y" in u_lo:
        scale = 1000.0
    elif "mm" in u_lo:
        scale = 1.0
    else:
        med_abs = float(np.nanmedian(np.abs(dst)))
        scale = 10.0 if (0.05 < med_abs < 5.0) else (1000.0 if med_abs <= 0.05 else 1.0)
    dst = dst * np.float32(scale)
    _save_tif(dst, out_tif)
    p5, p50, p95 = np.nanpercentile(dst, [5, 50, 95])
    return {"status": "fetched", "var": var_info, "scale_applied": scale, "p5": round(float(p5), 2), "p50": round(float(p50), 2), "p95": round(float(p95), 2)}


def main() -> int:
    print("[1/3] Fetching SoilGrids 1 km BDRICM (depth to R horizon, cm)...", flush=True)
    bdr = fetch_soilgrids_depth(BDR_URL, RAW_DIR / "bdr_depth_india_4km.tif", scale_div=1.0, max_valid=250.0)
    print("  BDRICM:", bdr, flush=True)

    print("[2/3] Fetching SoilGrids 1 km BDTICM (Pelletier absolute regolith depth -> m)...", flush=True)
    bdt = fetch_soilgrids_depth(BDT_URL, RAW_DIR / "bdt_regolith_india_4km.tif", scale_div=100.0, max_valid=30000.0)
    print("  BDTICM (m):", bdt, flush=True)

    print("[3/3] Fetching GRACE/GRACE-FO 20-year TWS Trend (Zenodo 18588536)...", flush=True)
    gr = fetch_grace_trend(RAW_DIR / "grace_tws_trend.nc", RAW_DIR / "grace_tws_india_4km.tif")
    print("  GRACE-FO (mm/yr):", gr, flush=True)

    # Quick physical sanity check on NW India (Punjab/Haryana ~30N, 76E) vs Central India (20N, 79E)
    spec = GridSpec()
    with rasterio.open(RAW_DIR / "grace_tws_india_4km.tif") as src:
        ga = src.read(1)
    r_nw, c_nw = spec.lat_lon_to_rc(30.5, 76.0)
    r_ce, c_ce = spec.lat_lon_to_rc(20.0, 79.0)
    r_igp, c_igp = spec.lat_lon_to_rc(26.5, 81.0)
    with rasterio.open(RAW_DIR / "bdt_regolith_india_4km.tif") as src:
        ba = src.read(1)
    r_dec, c_dec = spec.lat_lon_to_rc(18.4, 76.5)
    print(f"  SANITY GRACE-FO mm/yr: Punjab={ga[r_nw,c_nw]:.2f} | Central={ga[r_ce,c_ce]:.2f}")
    print(f"  SANITY Regolith m:     IGP(UP)={ba[r_igp,c_igp]:.1f}m | Deccan(Latur)={ba[r_dec,c_dec]:.1f}m")

    (RAW_DIR / "MANIFEST_V02.json").write_text(json.dumps({"bdr_cm": bdr, "bdt_m": bdt, "grace_tws_mm_yr": gr}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
