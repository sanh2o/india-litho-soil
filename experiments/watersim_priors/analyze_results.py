#!/usr/bin/env python3
"""Summarize isolated IndiaLithoSoil -> IndiaWaterSim physics prior experiment & residual analysis."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.stats import pearsonr, spearmanr

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw_results.json"
LS_BASINS = Path("IndiaLithoSoil/main/data/derived/basins_511_lithosoil.json")
IWS_CAL = Path("hydrodata/work/calibration.json")


def main() -> int:
    res = json.loads(RAW.read_text())
    ls_by_id = {str(b["id"]): b for b in json.loads(LS_BASINS.read_text())["basins"]}
    cal_raw = json.loads(IWS_CAL.read_text())
    cal_by_id = cal_raw.get("basins", cal_raw)

    # Compare Arm B vs Arm A paired improvement
    d_val = []
    improved = 0
    total = 0
    for bid, arms in res["per_basin"].items():
        a = arms.get("A_raw", {}).get("val_kge")
        b = arms.get("B_lithosoil", {}).get("val_kge")
        if a is not None and b is not None and np.isfinite(a) and np.isfinite(b):
            diff = b - a
            d_val.append(diff)
            total += 1
            if diff > 0:
                improved += 1

    # Check if LithoSoil attributes explain Arm C calibrated val_kge or fcM residuals
    correlations = {}
    for attr in ["clay_0_5", "sand_0_5", "pawc_mm_m", "ph_0_5", "soc_0_5", "bdt_m", "grace_tws_mm_yr"]:
        xs, ys = [], []
        for bid, arms in res["per_basin"].items():
            ck = arms.get("C_calibrated", {}).get("val_kge")
            ls = ls_by_id.get(bid, {})
            val = ls.get(attr)
            if ck is not None and val is not None and np.isfinite(ck) and np.isfinite(val):
                xs.append(float(val))
                ys.append(float(ck))
        if len(xs) >= 30:
            r, p = pearsonr(xs, ys)
            rho, _ = spearmanr(xs, ys)
            correlations[attr] = {"n": len(xs), "pearson_r": round(float(r), 3), "spearman_rho": round(float(rho), 3), "p_val": round(float(p), 4)}

    summary = {
        "arms": res["arms"],
        "b_vs_a": {
            "n_paired": total,
            "n_improved": improved,
            "pct_improved": round(improved / max(total, 1) * 100.0, 1),
            "median_delta_val_kge": round(float(np.median(d_val)), 4) if d_val else None,
            "mean_delta_val_kge": round(float(np.mean(d_val)), 4) if d_val else None,
        },
        "residual_correlations_vs_cal_val_kge": correlations,
    }
    (HERE / "results.json").write_text(json.dumps(summary, indent=2))

    # Write unfiltered RESULTS.md
    a_r = res["arms"]["A_raw"]
    b_r = res["arms"]["B_lithosoil"]
    c_r = res["arms"]["C_calibrated"]
    lines = [
        "# IndiaLithoSoil → IndiaWaterSim Physics Prior Experiment",
        "",
        "Isolated read-only experiment (`2000` warmup, `2001–2014` cal window, `2015–2020` held-out validation across 242 CWC/CAMELS-IND gauges). Zero edits to `IndiaWaterSim`.",
        "",
        "## Headline Results (Zero-Calibration Prior Swap)",
        "",
        "| Arm | Description | n (val) | Median Cal KGE | Median Val KGE | % Val KGE > 0 |",
        "|---|---|---:|---:|---:|---:|",
        f"| **Arm A** | IndiaWaterSim raw baseline priors | {a_r['n_val']} | {a_r['median_cal_kge']:.3f} | **{a_r['median_val_kge']:.3f}** | {a_r['pct_val_gt_0']}% |",
        f"| **Arm B** | IndiaLithoSoil v0.2 physical priors (no fitting) | {b_r['n_val']} | {b_r['median_cal_kge']:.3f} | **{b_r['median_val_kge']:.3f}** | {b_r['pct_val_gt_0']}% |",
        f"| **Arm C** | IndiaWaterSim calibrated benchmark (ref) | {c_r['n_val']} | {c_r['median_cal_kge']:.3f} | **{c_r['median_val_kge']:.3f}** | {c_r['pct_val_gt_0']}% |",
        "",
        f"**Paired Arm B vs. Arm A (held-out 2015–2020):** `{improved}/{total}` basins improved (**{summary['b_vs_a']['pct_improved']}%**), median `ΔKGE = {summary['b_vs_a']['median_delta_val_kge']:+.4f}` (mean `{summary['b_vs_a']['mean_delta_val_kge']:+.4f}`).",
        "",
        "## Residual Correlations vs. Calibrated Validation KGE",
        "",
        "| LithoSoil Attribute | n | Pearson r | Spearman ρ | p-value |",
        "|---|---:|---:|---:|---:|",
    ]
    for k, v in correlations.items():
        lines.append(f"| `{k}` | {v['n']} | {v['pearson_r']:+.3f} | {v['spearman_rho']:+.3f} | {v['p_val']:.4f} |")
    lines.append("")
    lines.append("_Unfiltered empirical result — reported as measured regardless of sign._")
    (HERE / "RESULTS.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
