# IndiaLithoSoil → IndiaWaterSim Physics Prior Experiment

Isolated read-only experiment (`2000` warmup, `2001–2014` cal window, `2015–2020` held-out validation across 242 CWC/CAMELS-IND gauges). Zero edits to `IndiaWaterSim`.

## Headline Results (Zero-Calibration Prior Swap)

| Arm | Description | n (val) | Median Cal KGE | Median Val KGE | % Val KGE > 0 |
|---|---|---:|---:|---:|---:|
| **Arm A** | IndiaWaterSim raw baseline priors | 225 | 0.058 | **-0.290** | 34.2% |
| **Arm B** | IndiaLithoSoil v0.2 physical priors (no fitting) | 225 | 0.101 | **-0.218** | 36.4% |
| **Arm C** | IndiaWaterSim calibrated benchmark (ref) | 225 | 0.484 | **0.054** | 53.8% |

**Paired Arm B vs. Arm A (held-out 2015–2020):** `129/225` basins improved (**57.3%**), median `ΔKGE = +0.0277` (mean `+0.8293`).

## Residual Correlations vs. Calibrated Validation KGE

| LithoSoil Attribute | n | Pearson r | Spearman ρ | p-value |
|---|---:|---:|---:|---:|
| `clay_0_5` | 225 | -0.042 | +0.101 | 0.5290 |
| `sand_0_5` | 225 | +0.001 | -0.179 | 0.9873 |
| `pawc_mm_m` | 225 | +0.071 | +0.346 | 0.2884 |
| `ph_0_5` | 225 | -0.098 | -0.235 | 0.1436 |
| `soc_0_5` | 225 | +0.087 | +0.084 | 0.1944 |
| `bdt_m` | 225 | +0.017 | -0.258 | 0.8048 |
| `grace_tws_mm_yr` | 225 | +0.035 | +0.191 | 0.6032 |

_Unfiltered empirical result — reported as measured regardless of sign._
