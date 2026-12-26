#!/usr/bin/env python3
"""Fetch 12 curated dry-season Sentinel-2 L2A 25x25 km type-locality chips via AWS Earth Search STAC."""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from PIL import Image, ImageDraw
from pyproj import Transformer
from rasterio.windows import from_bounds

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithosoil.grid import DERIVED_DIR, SENTINEL_DIR

STAC_URL = "https://earth-search.aws.element84.com/v1/search"
OUT_PX = 256
HALF_KM = 12.5

LOCALITIES: list[dict[str, Any]] = [
    {"id": "konkan_laterite_ratnagiri", "title": "Konkan Laterite Plateau (Ratnagiri)", "region": "Western Ghats", "lat": 16.99, "lon": 73.35, "caption": "Red ferricrete/jambha duricrust plateaus cut by green narrow paddy valleys on Deccan basalt."},
    {"id": "sahyadri_basalt_crest", "title": "Sahyadri Basalt Crest (Mahabaleshwar)", "region": "Western Ghats", "lat": 17.92, "lon": 73.66, "caption": "Dramatic escarpment flipping from >4,000 mm windward forest to dry eastern basalt benches."},
    {"id": "marathwada_black_vertisol", "title": "Marathwada Black Vertisol (Latur)", "region": "Deccan & Basalt", "lat": 18.40, "lon": 76.56, "caption": "Rain-shadow alkaline 2:1 smectite clays weathering dark gray/blue-black in dry-season SWIR."},
    {"id": "vidarbha_triple_junction", "title": "Vidarbha Triple Junction (Chandrapur)", "region": "Quadruple Junction", "lat": 19.96, "lon": 79.30, "caption": "Deccan basalt, Gondwana sandstone/coal seams, and Bastar craton colliding in one district."},
    {"id": "chhattisgarh_purana_ricebowl", "title": "Chhattisgarh Purana Basin (Raipur)", "region": "Quadruple Junction", "lat": 21.25, "lon": 81.63, "caption": "Flat Proterozoic limestone-shale plains hosting the Bhata–Matasi–Dorsa–Kanhar rice catena."},
    {"id": "bastar_craton_forest", "title": "Bastar Craton Forest (Jagdalpur)", "region": "Quadruple Junction", "lat": 19.08, "lon": 82.02, "caption": "Precambrian granite-gneiss-ironstone basement with dense forest cover and red-yellow soils."},
    {"id": "telangana_granite_chalka", "title": "Telangana Granite Chalka (Warangal)", "region": "Deccan & Basalt", "lat": 17.97, "lon": 79.59, "caption": "Dharwar granite inselbergs, bright sandy-loam red chalka uplands, and tank cascades."},
    {"id": "godavari_delta_alluvium", "title": "Godavari Delta Alluvium (Konaseema)", "region": "Peninsula & Coast", "lat": 16.58, "lon": 82.00, "caption": "Fine illitic alluvial-marine deltaic clays, distributary channels, and double-crop paddies."},
    {"id": "brahmaputra_acid_alluvium", "title": "Brahmaputra Braidplain (Majuli)", "region": "Northeast", "lat": 26.95, "lon": 94.17, "caption": "Active sandbar-rich foreland alluvium continuously reset and leached acidic by heavy rain."},
    {"id": "meghalaya_karst_plateau", "title": "Meghalaya Karst Shield (Sohra)", "region": "Northeast", "lat": 25.27, "lon": 91.73, "caption": "Uplifted Peninsular gneiss block capped by marine limestone and steep dissected gorges."},
    {"id": "nagaland_flysch_hills", "title": "Indo-Burman Flysch Hills (Kohima)", "region": "Northeast", "lat": 25.67, "lon": 94.11, "caption": "Crumpled Tertiary shale/sandstone ridges under Ultisol forest and shifting jhum mosaics."},
    {"id": "rann_kutch_evaporite", "title": "Great Rann Evaporite Flats (Kutch)", "region": "West Arid", "lat": 23.85, "lon": 69.80, "caption": "Bright halite-gypsum crusts and hyper-saline mudflats along the Banni grassland edge."},
]


def _make_placeholder(path: Path, title: str, subtitle: str) -> None:
    img = Image.new("RGB", (OUT_PX, OUT_PX), (235, 231, 222))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, OUT_PX - 10, OUT_PX - 10], outline=(140, 118, 96), width=2)
    draw.text((20, 96), "SENTINEL-2 PLACEHOLDER", fill=(120, 56, 38))
    draw.text((20, 120), title[:34], fill=(28, 27, 24))
    draw.text((20, 144), subtitle[:36], fill=(90, 86, 78))
    img.save(path, "PNG")


def _stretch_uint8(band: np.ndarray, lo_pct: float = 2.0, hi_pct: float = 98.0) -> np.ndarray:
    valid = np.isfinite(band) & (band > 0)
    if valid.sum() < 50:
        return np.zeros(band.shape, dtype=np.uint8)
    lo, hi = np.percentile(band[valid], [lo_pct, hi_pct])
    if hi <= lo:
        hi = lo + 1.0
    norm = np.clip((band - lo) / (hi - lo), 0.0, 1.0)
    return (norm * 255.0).astype(np.uint8)


def _search_best_scene(lat: float, lon: float, wgs_bbox: tuple[float, float, float, float]) -> dict[str, Any] | None:
    lon0, lat0, lon1, lat1 = wgs_bbox
    payload = json.dumps({
        "collections": ["sentinel-2-l2a"],
        "bbox": [lon0, lat0, lon1, lat1],
        "datetime": "2024-11-01T00:00:00Z/2026-04-30T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": 12}},
        "limit": 15,
    }).encode()
    req = urllib.request.Request(
        STAC_URL,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "IndiaLithoSoil/0.1"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        feats = json.loads(resp.read().decode()).get("features", [])
    if not feats:
        return None
    # Prefer scenes whose footprint covers 100% of the 25x25 km bbox, then lowest cloud cover & dry season
    def score(f):
        fb = f.get("bbox") or [0, 0, 0, 0]
        covers_w = max(0.0, min(lon1, fb[2]) - max(lon0, fb[0])) / max(lon1 - lon0, 1e-6)
        covers_h = max(0.0, min(lat1, fb[3]) - max(lat0, fb[1])) / max(lat1 - lat0, 1e-6)
        cov_pen = (1.0 - min(covers_w, covers_h)) * 200.0
        cc = float(f["properties"].get("eo:cloud_cover", 100.0))
        dt = f["properties"].get("datetime", "")
        mon = int(dt[5:7]) if len(dt) >= 7 else 6
        dry_pen = 0.0 if mon in (1, 2, 3, 4, 11, 12) else 15.0
        return cov_pen + cc + dry_pen
    feats.sort(key=score)
    return feats[0]


def _read_band_window(href: str, wgs_bbox: tuple[float, float, float, float]) -> np.ndarray:
    lon0, lat0, lon1, lat1 = wgs_bbox
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_TIMEOUT="25"):
        with rasterio.open(href) as src:
            tf = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
            xs = [lon0, lon1, lon1, lon0]
            ys = [lat0, lat0, lat1, lat1]
            px, py = tf.transform(xs, ys)
            # Never clamp bbox to tile edge — boundless=True preserves true square aspect ratio!
            win = from_bounds(min(px), min(py), max(px), max(py), transform=src.transform)
            arr = src.read(1, window=win, out_shape=(OUT_PX, OUT_PX), resampling=rasterio.enums.Resampling.bilinear, boundless=True, fill_value=0)
            return arr.astype(np.float32)


def fetch_locality(loc: dict[str, Any]) -> dict[str, Any]:
    lid = loc["id"]
    rgb_path = SENTINEL_DIR / f"{lid}_rgb.png"
    geol_path = SENTINEL_DIR / f"{lid}_geol.png"
    lat, lon = loc["lat"], loc["lon"]
    dlat = HALF_KM / 111.195
    dlon = HALF_KM / (111.195 * np.cos(np.deg2rad(lat)))
    wgs_bbox = (lon - dlon, lat - dlat, lon + dlon, lat + dlat)

    try:
        scene = _search_best_scene(lat, lon, wgs_bbox)
        if not scene:
            raise RuntimeError("No <12% cloud dry-season scene found")
        assets = scene["assets"]
        # Earth Search v1 asset names
        red = _read_band_window(assets["red"]["href"], wgs_bbox)
        green = _read_band_window(assets["green"]["href"], wgs_bbox)
        blue = _read_band_window(assets["blue"]["href"], wgs_bbox)
        nir = _read_band_window(assets["nir"]["href"], wgs_bbox)
        swir16 = _read_band_window(assets["swir16"]["href"], wgs_bbox)
        swir22 = _read_band_window(assets["swir22"]["href"], wgs_bbox)

        valid = (red > 0) & (nir > 0) & (swir16 > 0) & (swir22 > 0)
        if valid.mean() < 0.25:
            raise RuntimeError(f"Scene covers only {valid.mean()*100:.0f}% of window")

        rgb = np.stack([_stretch_uint8(red), _stretch_uint8(green), _stretch_uint8(blue)], axis=-1)
        # Geology/Soil false-color: R=SWIR22 (clay/rock/bare soil), G=NIR (veg), B=Blue (water/iron contrast)
        geol = np.stack([_stretch_uint8(swir22), _stretch_uint8(nir), _stretch_uint8(blue)], axis=-1)

        Image.fromarray(rgb, mode="RGB").save(rgb_path, "PNG", optimize=True)
        Image.fromarray(geol, mode="RGB").save(geol_path, "PNG", optimize=True)

        # Compute bare-soil / spectral ratios (scaled reflectance ratios are scale-invariant)
        ndvi = np.where(valid, (nir - red) / np.maximum(nir + red, 1.0), np.nan)
        bare = valid & (ndvi < 0.25)
        mean_ndvi = float(np.nanmean(ndvi))
        bare_pct = float(bare.sum() / max(valid.sum(), 1) * 100.0)
        if bare.sum() >= 30:
            clay_idx = float(np.median(swir16[bare] / np.maximum(swir22[bare], 1.0)))
            iron_idx = float(np.median(red[bare] / np.maximum(blue[bare], 1.0)))
        else:
            clay_idx = float(np.median(swir16[valid] / np.maximum(swir22[valid], 1.0)))
            iron_idx = float(np.median(red[valid] / np.maximum(blue[valid], 1.0)))

        return {
            **loc,
            "status": "live",
            "scene_id": scene["id"],
            "acquisition_date": scene["properties"].get("datetime", "")[:10],
            "cloud_cover_pct": round(float(scene["properties"].get("eo:cloud_cover", 0.0)), 2),
            "bbox": [round(x, 4) for x in wgs_bbox],
            "rgb_file": f"sentinel/{rgb_path.name}",
            "geol_file": f"sentinel/{geol_path.name}",
            "metrics": {
                "mean_ndvi": round(mean_ndvi, 3),
                "bare_soil_pct": round(bare_pct, 1),
                "clay_mineral_ratio_swir": round(clay_idx, 3),
                "iron_oxide_ratio_red_blue": round(iron_idx, 3),
                "valid_pct": round(float(valid.mean() * 100.0), 1),
            },
        }
    except Exception as exc:
        print(f"  [placeholder] {lid}: {exc}", flush=True)
        _make_placeholder(rgb_path, loc["title"], "RGB chip pending")
        _make_placeholder(geol_path, loc["title"], "SWIR Geology chip pending")
        return {
            **loc,
            "status": "placeholder",
            "error": str(exc),
            "bbox": [round(x, 4) for x in wgs_bbox],
            "rgb_file": f"sentinel/{rgb_path.name}",
            "geol_file": f"sentinel/{geol_path.name}",
            "metrics": {},
        }


def main() -> int:
    SENTINEL_DIR.mkdir(parents=True, exist_ok=True)
    chips = []
    for i, loc in enumerate(LOCALITIES, 1):
        print(f"[{i:2d}/{len(LOCALITIES)}] {loc['id']} ...", flush=True)
        res = fetch_locality(loc)
        chips.append(res)
        print(f"     -> {res['status']} {res.get('acquisition_date','')} cc={res.get('cloud_cover_pct','')} bare={res['metrics'].get('bare_soil_pct','')}% claySWIR={res['metrics'].get('clay_mineral_ratio_swir','')} Fe={res['metrics'].get('iron_oxide_ratio_red_blue','')}", flush=True)

    out = {
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "Sentinel-2 L2A (ESA Copernicus via AWS Earth Search STAC)",
        "composite_rgb": "True color (R=B04 Red, G=B03 Green, B=B02 Blue; 2–98% stretch)",
        "composite_geol": "Geology/Vegetation false-color (R=B12 SWIR2, G=B08 NIR, B=B02 Blue)",
        "chips": chips,
    }
    (DERIVED_DIR / "sentinel_chips.json").write_text(json.dumps(out, indent=2))
    print(f"Done! {sum(1 for c in chips if c['status']=='live')}/{len(chips)} live Sentinel-2 chips.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
