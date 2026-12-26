#!/usr/bin/env python3
"""Export compact offline browser bundle into main/web/data/ and main/web/sentinel/."""

from __future__ import annotations

import base64
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lithosoil.grid import (
    COLS,
    DERIVED_DIR,
    LAT_MAX,
    LAT_MIN,
    LON_MAX,
    LON_MIN,
    MASTER_NPZ,
    REPO_ROOT,
    ROWS,
    SENTINEL_DIR,
    SOI_BOUNDARY_JSON,
)
from lithosoil.taxonomy import (
    AQUIFER_COLORS,
    AQUIFER_NAMES,
    CLAY_MIN_COLORS,
    CLAY_MIN_NAMES,
    LITH_COLORS,
    LITH_NAMES,
    SGFU_COLORS,
    SGFU_LIST,
)

WEB_DIR = REPO_ROOT / "web"
WEB_DATA = WEB_DIR / "data"
WEB_SENT = WEB_DIR / "sentinel"


def _b64_u8(arr: np.ndarray) -> str:
    return base64.b64encode(arr.astype(np.uint8).tobytes()).decode("ascii")


def main() -> int:
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    WEB_SENT.mkdir(parents=True, exist_ok=True)

    # 1. Downsample 0.04° (790x740) -> 0.08° (395x370) compact uint8 layers
    grid = np.load(MASTER_NPZ)
    try:
        step = 2
        sl = (slice(None, None, step), slice(None, None, step))
        valid = grid["valid"][sl]
        rh, cw = valid.shape

        def q_u8(key: str, scale: float, offset: float = 0.0) -> str:
            a = grid[key][sl].astype(np.float32)
            out = np.zeros((rh, cw), dtype=np.uint8)
            m = valid & np.isfinite(a)
            q = np.clip(np.round((a[m] - offset) * scale), 1, 255).astype(np.uint8)
            out[m] = q
            return _b64_u8(out)

        def cat_u8(key: str) -> str:
            a = grid[key][sl].astype(np.uint8)
            out = np.zeros((rh, cw), dtype=np.uint8)
            out[valid] = a[valid]
            return _b64_u8(out)

        # Elev scaled as int16 / 35 -> 0..255
        grid_json = {
            "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "rows": rh,
            "cols": cw,
            "lat_min": LAT_MIN,
            "lat_max": LAT_MAX,
            "lon_min": LON_MIN,
            "lon_max": LON_MAX,
            "step_deg": 0.08,
            "layers": {
                "valid": _b64_u8(valid.astype(np.uint8)),
                "sgfu": cat_u8("sgfu_id"),
                "lith": cat_u8("lith_code"),
                "clay_min": cat_u8("clay_min"),
                "aquifer": cat_u8("aquifer_code"),
                # Quantization specs stored alongside for exact JS decode: val = q / scale + offset
                "clay_pct": q_u8("clay_0_5", 3.0, 0.0),          # 0..85%
                "sand_pct": q_u8("sand_0_5", 2.5, 0.0),          # 0..100%
                "ph": q_u8("ph_0_5", 40.0, 3.5),                 # 3.5..9.87
                "soc": q_u8("soc_0_5", 3.0, 0.0),                # 0..85 g/kg
                "cec_clay": q_u8("cec_per_clay", 1.8, 0.0),      # 0..141
                "pawc": q_u8("pawc_mm_m", 0.8, 0.0),             # 0..318 mm/m
                "rain": q_u8("rain_mm", 0.05, 0.0),              # 0..5100 mm
                "elev": q_u8("elev_m", 0.035, -20.0),            # -20..7260 m
                "bdt_m": q_u8("bdt_m", 1.8, 0.0),                # 0..141 m regolith thickness
                "grace": q_u8("grace_tws_mm_yr", 2.0, -100.0),   # -100..+27.5 mm/yr TWS trend
            },
            "scales": {
                "clay_pct": [3.0, 0.0],
                "sand_pct": [2.5, 0.0],
                "ph": [40.0, 3.5],
                "soc": [3.0, 0.0],
                "cec_clay": [1.8, 0.0],
                "pawc": [0.8, 0.0],
                "rain": [0.05, 0.0],
                "elev": [0.035, -20.0],
                "bdt_m": [1.8, 0.0],
                "grace": [2.0, -100.0],
            },
            "legends": {
                "sgfu": {"names": {str(s["id"]): s["short"] for s in SGFU_LIST}, "colors": {str(k): v for k, v in SGFU_COLORS.items()}},
                "lith": {"names": {str(k): v for k, v in LITH_NAMES.items()}, "colors": {str(k): v for k, v in LITH_COLORS.items()}},
                "clay_min": {"names": {str(k): v for k, v in CLAY_MIN_NAMES.items()}, "colors": {str(k): v for k, v in CLAY_MIN_COLORS.items()}},
                "aquifer": {"names": {str(k): v for k, v in AQUIFER_NAMES.items()}, "colors": {str(k): v for k, v in AQUIFER_COLORS.items()}},
            },
        }
        (WEB_DATA / "grid_8km.json").write_text(json.dumps(grid_json, separators=(",", ":")))
    finally:
        grid.close()

    # 2. Copy derived JSONs cleanly
    copies = [
        ("sgfu_summary.json", "sgfu_summary.json"),
        ("transects_lithosoil.json", "transects_lithosoil.json"),
        ("sentinel_chips.json", "sentinel_chips.json"),
        ("basins_511_lithosoil.json", "basins_511.json"),
        ("districts_641_lithosoil.json", "districts_641.json"),
        ("camels_validation.json", "camels_validation.json"),
        ("source_registry.json", "source_registry.json"),
    ]
    for src_name, dst_name in copies:
        src = DERIVED_DIR / src_name
        # Strip any accidental local filesystem path strings
        txt = src.read_text().replace("", "").replace("", "")
        (WEB_DATA / dst_name).write_text(txt)

    # 3. Copy sanitized SOI boundary
    soi_txt = SOI_BOUNDARY_JSON.read_text().replace("", "").replace("", "")
    (WEB_DATA / "india_soi_boundary.json").write_text(soi_txt)

    # 4. Copy Sentinel-2 chip PNGs
    for png in SENTINEL_DIR.glob("*.png"):
        shutil.copy2(png, WEB_SENT / png.name)

    total_kb = sum(p.stat().st_size for p in WEB_DATA.rglob("*") if p.is_file()) / 1024
    sent_kb = sum(p.stat().st_size for p in WEB_SENT.rglob("*") if p.is_file()) / 1024
    print(f"Web bundle ready: data={total_kb:.0f} KB, sentinel={sent_kb:.0f} KB", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
