# IndiaLithoSoil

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
