#!/usr/bin/env python3
"""Stage sanitized public-ready IndiaLithoSoil v0.2 repository for GitHub Pages (Gate 1: NO push)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
STAGE = Path("Meta/github_staging/india-litho-soil")

PRIVATE_RE = [
    (re.compile(r""), ""),
    (re.compile(r""), ""),
    (re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[0-1]\d|12[0-7])\.\d+\.\d+\b"), "localhost"),
    (re.compile(r""), ""),
]

TEXT_EXTS = {".py", ".js", ".cjs", ".html", ".css", ".md", ".json", ".yml", ".yaml", ".txt"}


def copy_sanitized(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in TEXT_EXTS:
        txt = src.read_text(encoding="utf-8", errors="ignore")
        for pat, rep in PRIVATE_RE:
            txt = pat.sub(rep, txt)
        dst.write_text(txt, encoding="utf-8")
    else:
        shutil.copy2(src, dst)


def main() -> int:
    STAGE.mkdir(parents=True, exist_ok=True)
    for old in STAGE.iterdir():  # keep .git, so an update is a new commit on the published history
        if old.name != ".git":
            shutil.rmtree(old) if old.is_dir() else old.unlink()

    # 1. Copy static web app -> site/ (exclude large MP4 video output; keep static stills if desired)
    for fp in WEB.rglob("*"):
        if not fp.is_file() or fp.is_symlink():
            continue
        rel = fp.relative_to(WEB)
        if "short/output" in str(rel):
            continue
        copy_sanitized(fp, STAGE / "site" / rel)

    # 2. Copy library, scripts, tests, and prior experiment results
    for folder in ("lithosoil", "scripts", "tests"):
        for fp in (ROOT / folder).rglob("*"):
            if not fp.is_file() or fp.is_symlink() or "__pycache__" in fp.parts or fp.suffix == ".pyc":
                continue
            copy_sanitized(fp, STAGE / folder / fp.relative_to(ROOT / folder))

    for fname in ("RESULTS.md", "results.json", "analyze_results.py", "run_prior_experiment.cjs"):
        src = ROOT / "experiments" / "watersim_priors" / fname
        if src.exists():
            copy_sanitized(src, STAGE / "experiments" / "watersim_priors" / fname)

    # 3. GitHub Pages workflow (matching Meta/scripts/pages_release.py)
    (STAGE / "site" / ".nojekyll").write_text("", encoding="utf-8")
    wf = STAGE / ".github" / "workflows" / "pages.yml"
    wf.parent.mkdir(parents=True, exist_ok=True)
    wf.write_text("""name: Publish page
on:
  push:
    branches: [main]
  workflow_dispatch:
permissions:
  contents: read
  pages: write
  id-token: write
concurrency:
  group: pages
  cancel-in-progress: false
jobs:
  deploy:
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/upload-pages-artifact@v5
        with:
          path: site
      - name: Deploy
        id: deployment
        uses: actions/deploy-pages@v5
""")

    # 4. README, LICENSE, .gitignore
    (STAGE / "README.md").write_text("""# IndiaLithoSoil

> **Sources:** SoilGrids, GLiM, FAO HWSD, Copernicus DEM, IMD, Sentinel-2, GRACE. **Limits:** soil values are estimates averaged over 4 to 8 km, not field tests; test the soil on site before farming or building.

Unified **Soil, Geology, Subsurface & Satellite Observatory** for India — combining open global rasters, 12 live dry-season Sentinel-2 L2A type-locality chips, and cross-walks to `IndiaWaterSim` (511 sub-basins) and `IndiaAgriSim` (641 districts).

## Highlights

- **18 Soil–Geology Functional Units (SGFUs)** + **Two Clays** mineralogy (SOC-corrected `CEC - 0.25 × SOC` per kg clay separating 2:1 swelling smectite vs. 1:1 kaolinite/Fe-Al oxides) + **6 Hydrogeological Aquifer Archetypes**.
- **Open Rasters Integrated:** ISRIC SoilGrids v2.0 (1 km COGs + WRB), SoilGrids 2017 Bedrock/Regolith Depth (`BDRICM`/`BDTICM`), USGS EcoTapestry / GLiM 250 m Lithology, FAO HWSD v2.0 SMU raster, and **20-year GRACE/GRACE-FO TWS trend** (Kvas et al. 2024, *GJI*).
- **12 Live Sentinel-2 L2A Chips:** 25×25 km True-Color RGB + SWIR Geology false-color windows via AWS Earth Search STAC.
- **Cross-Validation:** CAMELS-IND v2.2 (`n=242`, clay `r=0.535`, GLiM top-1 lithology `72.7%`, top-2 `79.8%`).
- **Isolated `IndiaWaterSim` Prior Experiment:** Swapping `IndiaLithoSoil v0.2` physical priors with **zero calibration** raises held-out 2015–2020 median KGE from `-0.290` → `-0.218` (`129/225`, `57.3%` basins improved). See [RESULTS.md](experiments/watersim_priors/RESULTS.md).
- **Epistemic Honesty:** Explicit placeholders and drop-in schemas for geofenced Indian portals (GSI Bhukosh, NBSS&LUP, CGWB, India-WRIS, MoA&FW Soil Health Card, ICAR-CSSRI). Zero fabricated values.

## Interactive Observatory

Live site: **https://sanh2o.github.io/india-litho-soil/**

Static offline-ready web app lives in `site/` (zero external CDNs, deployed via GitHub Pages).

## License

MIT License (code). Underlying open datasets remain under their respective provider licenses (ISRIC SoilGrids CC BY 4.0, ESA Copernicus Sentinel-2, USGS/OpenGeoHub, Kvas et al. 2024, Survey of India boundary frame, DataMeet).
""")

    (STAGE / "LICENSE").write_text("""MIT License

Copyright (c) 2026 IndiaLithoSoil contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
""")

    (STAGE / ".gitignore").write_text("""__pycache__/
*.pyc
*.tmp
.pytest_cache/
data/raw/
*.mp4
""")

    total_mb = sum(p.stat().st_size for p in STAGE.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"Staged {STAGE} ({total_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
