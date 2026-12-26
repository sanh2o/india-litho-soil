"""CLI for IndiaLithoSoil: status, query, basin, district, transect, catalog."""

from __future__ import annotations

import argparse
import json
import sys

from .grid import DERIVED_DIR, query_master_grid


def _print_json(obj: object) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_status(_args: argparse.Namespace) -> int:
    sgfu = json.loads((DERIVED_DIR / "sgfu_summary.json").read_text())
    val = json.loads((DERIVED_DIR / "camels_validation.json").read_text())
    reg = json.loads((DERIVED_DIR / "source_registry.json").read_text())
    sent = json.loads((DERIVED_DIR / "sentinel_chips.json").read_text())
    out = {
        "sgfu_count": len(sgfu["provinces"]),
        "total_valid_area_km2": sgfu["total_area_km2"],
        "sentinel_chips_total": len(sent["chips"]),
        "sentinel_chips_live": sum(1 for c in sent["chips"] if c["status"] == "live"),
        "registry_counts": reg["counts"],
        "camels_validation": {
            "n_matched": val["n_matched"],
            "metrics": {k: {"r": v["pearson_r"], "mae": v["mae"]} for k, v in val["continuous"].items()},
            "lith_top1_agree_pct": val["lithology"]["top1_agreement_pct"],
        },
    }
    _print_json(out)
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    res = query_master_grid(args.lat, args.lon)
    _print_json(res)
    return 0 if res.get("ok") else 1


def cmd_basin(args: argparse.Namespace) -> int:
    data = json.loads((DERIVED_DIR / "basins_511_lithosoil.json").read_text())
    q = args.id.strip().lower()
    hits = [b for b in data["basins"] if b["id"].lower() == q or q in b["name"].lower()]
    if not hits:
        print(f"No basin matched '{args.id}'", file=sys.stderr)
        return 1
    _print_json(hits[0] if len(hits) == 1 else hits[:5])
    return 0


def cmd_district(args: argparse.Namespace) -> int:
    data = json.loads((DERIVED_DIR / "districts_641_lithosoil.json").read_text())
    q = args.name.strip().lower()
    hits = [d for d in data["districts"] if d["district"].lower() == q]
    if not hits:
        hits = [d for d in data["districts"] if q in d["district"].lower()]
    if not hits:
        print(f"No district matched '{args.name}'", file=sys.stderr)
        return 1
    _print_json(hits[0] if len(hits) == 1 else hits[:5])
    return 0


def cmd_transect(args: argparse.Namespace) -> int:
    data = json.loads((DERIVED_DIR / "transects_lithosoil.json").read_text())
    tmap = {t["id"]: t for t in data["transects"]}
    if args.id not in tmap:
        print(f"Unknown transect '{args.id}'. Available: {list(tmap)}", file=sys.stderr)
        return 1
    t = tmap[args.id]
    _print_json({k: v for k, v in t.items() if k != "points"} | {"n_points": len(t["points"]), "sample_ends": [t["points"][0], t["points"][-1]]})
    return 0


def cmd_catalog(_args: argparse.Namespace) -> int:
    _print_json(json.loads((DERIVED_DIR / "source_registry.json").read_text()))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lithosoil", description="IndiaLithoSoil unified soil, geology & satellite CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status").set_defaults(func=cmd_status)

    pq = sub.add_parser("query")
    pq.add_argument("--lat", type=float, required=True)
    pq.add_argument("--lon", type=float, required=True)
    pq.set_defaults(func=cmd_query)

    pb = sub.add_parser("basin")
    pb.add_argument("id")
    pb.set_defaults(func=cmd_basin)

    pd = sub.add_parser("district")
    pd.add_argument("name")
    pd.set_defaults(func=cmd_district)

    pt = sub.add_parser("transect")
    pt.add_argument("id")
    pt.set_defaults(func=cmd_transect)

    sub.add_parser("catalog").set_defaults(func=cmd_catalog)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
