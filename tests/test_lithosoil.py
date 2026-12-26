"""Automated verification suite for IndiaLithoSoil."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
DERIVED = ROOT / "data" / "derived"
WEB = ROOT / "web"
PY = sys.executable


def test_derived_files_exist_and_counts():
    sgfu = json.loads((DERIVED / "sgfu_summary.json").read_text())
    assert len(sgfu["provinces"]) == 18
    # Shares are shares of India (official area 3,287,263 km2), not of the whole grid with sea and neighbours
    assert abs(sgfu["total_area_km2"] / 3_287_263 - 1) < 0.01
    assert abs(sum(p["area_pct"] for p in sgfu["provinces"]) - 100.0) < 0.1
    assert abs(sum(p["area_km2"] for p in sgfu["provinces"]) - sgfu["total_area_km2"]) < 20
    assert (WEB / "data" / "sgfu_summary.json").read_text() == (DERIVED / "sgfu_summary.json").read_text()

    basins = json.loads((DERIVED / "basins_511_lithosoil.json").read_text())
    assert basins["count"] == 511 and len(basins["basins"]) == 511

    districts = json.loads((DERIVED / "districts_641_lithosoil.json").read_text())
    assert districts["count"] == 641 and len(districts["districts"]) == 641

    sent = json.loads((DERIVED / "sentinel_chips.json").read_text())
    assert len(sent["chips"]) == 12
    for c in sent["chips"]:
        assert (WEB / c["rgb_file"]).exists()
        assert (WEB / c["geol_file"]).exists()


def test_physical_invariants_on_master_grid():
    g = np.load(DERIVED / "india_lithosoil_4km.npz")
    v = g["valid"]
    assert v.sum() > 240_000

    tex = g["clay_0_5"][v] + g["sand_0_5"][v] + g["silt_0_5"][v]
    tex = tex[np.isfinite(tex)]
    pct_ok = float(((tex >= 95.0) & (tex <= 105.0)).mean())
    assert pct_ok >= 0.99, f"Texture sum in [95,105] was only {pct_ok:.3%}"

    ph = g["ph_0_5"][v]
    ph = ph[np.isfinite(ph)]
    assert float(ph.min()) >= 3.5 and float(ph.max()) <= 9.8

    pawc = g["pawc_mm_m"][v]
    pawc = pawc[np.isfinite(pawc)]
    assert float(pawc.min()) >= 0.0


def test_scientific_domain_hypotheses():
    tr = json.loads((DERIVED / "transects_lithosoil.json").read_text())["transects"]
    tmap = {t["id"]: t for t in tr}

    # Western Ghats: west (lon < 74.0) wetter and more acidic than east rain shadow (lon > 74.5)
    wg = tmap["western_ghats_catena"]["points"]
    west = [p for p in wg if p["lon"] < 74.0 and p["ph"] and p["rain_mm"]]
    east = [p for p in wg if p["lon"] > 74.5 and p["ph"] and p["rain_mm"]]
    assert np.median([p["rain_mm"] for p in west]) > np.median([p["rain_mm"] for p in east])
    assert np.median([p["ph"] for p in west]) < np.median([p["ph"] for p in east])

    # Vidarbha-CG-TS-AP transect spans >= 3 GLiM lithology classes
    quad = tmap["vidarbha_cg_quadruple"]
    assert len(quad["unique_lith_codes"]) >= 3

    # Deccan Vertisol districts have higher CEC/clay and higher pH than lateritic Ghats/NE districts
    dists = json.loads((DERIVED / "districts_641_lithosoil.json").read_text())["districts"]
    vert = [d for d in dists if d["sgfu_id"] == 3 and d["cec_per_clay"] and d["ph_0_5"]]
    lat_d = [d for d in dists if d["sgfu_id"] in (1, 2, 14, 15) and d["cec_per_clay"] and d["ph_0_5"]]
    assert vert and lat_d
    assert np.median([d["cec_per_clay"] for d in vert]) > np.median([d["cec_per_clay"] for d in lat_d])
    assert np.median([d["ph_0_5"] for d in vert]) > np.median([d["ph_0_5"] for d in lat_d])


def test_camels_cross_validation():
    val = json.loads((DERIVED / "camels_validation.json").read_text())
    assert val["n_matched"] >= 200
    # Note: CAMELS-IND v2.2 uses coarse polygon HWSD v1.2 (only 10 unique clay & 14 unique sand values)
    assert val["continuous"]["clay_pct"]["pearson_r"] > 0.50
    assert val["continuous"]["sand_pct"]["pearson_r"] > 0.30
    assert val["lithology"]["top1_agreement_pct"] >= 65.0


def test_cli_smoke():
    for args in [
        ["status"],
        ["query", "--lat", "19.96", "--lon", "79.30"],
        ["basin", "03002"],
        ["district", "Chandrapur"],
    ]:
        res = subprocess.run([PY, "-m", "lithosoil", *args], cwd=ROOT, capture_output=True, text=True, check=True)
        parsed = json.loads(res.stdout)
        assert parsed


def test_no_private_paths_in_web():
    hits = []
    for p in WEB.rglob("*"):
        if p.is_file() and p.suffix in (".html", ".css", ".js", ".json"):
            if "/home/dev" in p.read_text(errors="ignore"):
                hits.append(str(p))
    assert not hits, f"Private paths leaked in web/: {hits}"
