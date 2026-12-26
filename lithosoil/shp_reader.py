"""Pure-Python ESRI Shapefile (.shp) + dBase III (.dbf) reader -> Shapely geometries."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union


def _read_dbf(dbf_path: Path) -> list[dict[str, Any]]:
    data = dbf_path.read_bytes()
    if len(data) < 32:
        raise ValueError(f"DBF too small: {dbf_path}")
    num_records, header_len, record_len = struct.unpack_from("<IHH", data, 4)
    fields: list[tuple[str, str, int, int]] = []
    pos = 32
    while pos < header_len - 1 and data[pos] != 0x0D:
        raw_name = data[pos : pos + 11].split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
        ftype = chr(data[pos + 11])
        flen = data[pos + 16]
        fdec = data[pos + 17]
        fields.append((raw_name, ftype, flen, fdec))
        pos += 32

    records: list[dict[str, Any]] = []
    rec_start = header_len
    for i in range(num_records):
        off = rec_start + i * record_len
        if off + record_len > len(data):
            break
        deleted = data[off] == 0x2A
        cur = off + 1
        row: dict[str, Any] = {}
        for name, ftype, flen, fdec in fields:
            raw = data[cur : cur + flen]
            cur += flen
            txt = raw.decode("utf-8", errors="replace").strip().replace("\x00", "")
            if not txt or txt == "*":
                row[name] = None
            elif ftype in ("N", "F"):
                try:
                    row[name] = float(txt) if (fdec > 0 or "." in txt or "e" in txt.lower()) else int(txt)
                except ValueError:
                    row[name] = txt
            elif ftype == "I":
                row[name] = struct.unpack_from("<i", raw, 0)[0]
            elif ftype == "L":
                row[name] = txt.upper() in ("T", "Y", "1")
            else:
                row[name] = txt
        if not deleted:
            records.append(row)
    return records


def _signed_ring_area(coords: list[tuple[float, float]]) -> float:
    area = 0.0
    n = len(coords)
    for i in range(n - 1):
        x1, y1 = coords[i]
        x2, y2 = coords[i + 1]
        area += (x1 * y2) - (x2 * y1)
    return 0.5 * area


def _rings_to_geometry(parts: list[list[tuple[float, float]]]) -> Polygon | MultiPolygon | None:
    if not parts:
        return None
    # ESRI spec: clockwise (negative signed area) = outer ring, CCW = hole
    outers: list[list[tuple[float, float]]] = []
    holes: list[list[tuple[float, float]]] = []
    for ring in parts:
        if len(ring) < 4:
            continue
        if ring[0] != ring[-1]:
            ring = ring + [ring[0]]
        if _signed_ring_area(ring) < 0:
            outers.append(ring)
        else:
            holes.append(ring)

    if not outers:
        # Fallback if winding order is inverted
        polys = [Polygon(r) for r in parts if len(r) >= 4]
        polys = [p.buffer(0) if not p.is_valid else p for p in polys if p.area > 0]
        if not polys:
            return None
        return unary_union(polys)

    if not holes:
        polys = [Polygon(o) for o in outers]
        polys = [p.buffer(0) if not p.is_valid else p for p in polys if p.area > 0]
        if not polys:
            return None
        return polys[0] if len(polys) == 1 else MultiPolygon(polys)

    outer_polys = [Polygon(o) for o in outers]
    outer_holes: list[list[list[tuple[float, float]]]] = [[] for _ in outers]
    for h in holes:
        hp = Polygon(h)
        rep = hp.representative_point()
        assigned = False
        for idx, op in enumerate(outer_polys):
            if op.contains(rep) or op.intersects(rep):
                outer_holes[idx].append(h)
                assigned = True
                break
        if not assigned:
            # If hole wasn't matched, keep as separate polygon only if valid
            pass

    built: list[Polygon] = []
    for o, hs in zip(outers, outer_holes):
        p = Polygon(o, hs)
        if not p.is_valid:
            p = p.buffer(0)
        if not p.is_empty:
            if p.geom_type == "MultiPolygon":
                built.extend(list(p.geoms))
            elif p.geom_type == "Polygon":
                built.append(p)
    if not built:
        return None
    return built[0] if len(built) == 1 else MultiPolygon(built)


def read_shapefile(shp_path: str | Path) -> list[tuple[dict[str, Any], Polygon | MultiPolygon | None]]:
    """Read an ESRI Polygon shapefile (.shp + .dbf) into (attrs, shapely_geom) pairs."""
    shp = Path(shp_path)
    dbf = shp.with_suffix(".dbf")
    if not shp.exists():
        raise FileNotFoundError(shp)
    if not dbf.exists():
        raise FileNotFoundError(dbf)

    attrs = _read_dbf(dbf)
    data = shp.read_bytes()
    file_len_bytes = struct.unpack_from(">i", data, 24)[0] * 2
    pos = 100
    geoms: list[Polygon | MultiPolygon | None] = []
    while pos + 8 <= min(len(data), file_len_bytes):
        _rec_num, content_len_words = struct.unpack_from(">ii", data, pos)
        pos += 8
        rec_end = pos + content_len_words * 2
        if rec_end > len(data):
            break
        shape_type = struct.unpack_from("<i", data, pos)[0]
        if shape_type == 0:
            geoms.append(None)
        elif shape_type in (5, 15, 25):  # Polygon, PolygonZ, PolygonM
            num_parts, num_points = struct.unpack_from("<ii", data, pos + 36)
            parts_idx = list(struct.unpack_from(f"<{num_parts}i", data, pos + 44))
            pts_off = pos + 44 + 4 * num_parts
            raw_pts = struct.unpack_from(f"<{num_points * 2}d", data, pts_off)
            coords = [(raw_pts[2 * k], raw_pts[2 * k + 1]) for k in range(num_points)]
            parts: list[list[tuple[float, float]]] = []
            for p_i in range(num_parts):
                s = parts_idx[p_i]
                e = parts_idx[p_i + 1] if p_i + 1 < num_parts else num_points
                parts.append(coords[s:e])
            geoms.append(_rings_to_geometry(parts))
        else:
            raise ValueError(f"Unsupported shapefile type {shape_type} in {shp}")
        pos = rec_end

    if len(attrs) != len(geoms):
        raise ValueError(f"DBF/SHP record mismatch in {shp}: {len(attrs)} vs {len(geoms)}")
    return list(zip(attrs, geoms))
