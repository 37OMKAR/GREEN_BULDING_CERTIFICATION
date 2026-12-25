"""Minimal geometry helpers (no external deps). Area uses a local equirectangular projection: adequate for site-scale polygons."""
import math
R = 6371008.8
class GeoError(ValueError): pass
MAX_SITE_POINTS = 2000      # the crossing-edge check grows with the square of this

def parse_ring(coords):
    """coords: [[lon, lat], ...] closed or open. Returns closed ring."""
    if not isinstance(coords, list) or len(coords) < 3: raise GeoError("polygon needs at least 3 points")
    for p in coords:
        if not isinstance(p, (list, tuple)) or len(p) != 2 or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v == v for v in p): raise GeoError(f"invalid coordinate {p} (expected [lon, lat] numbers)")
        if not (-180 <= p[0] <= 180) or not (-90 <= p[1] <= 90): raise GeoError(f"invalid coordinate {p} (expected [lon, lat])")
    ring = [list(map(float, p)) for p in coords]
    if max(p[0] for p in ring) - min(p[0] for p in ring) > 180: raise GeoError("a polygon that crosses the 180 degree line is not supported")
    if ring[0] != ring[-1]: ring.append(ring[0])
    if len(ring) < 4: raise GeoError("polygon needs at least 3 distinct points")
    return ring

def area_m2(ring):
    lat0 = math.radians(sum(p[1] for p in ring) / len(ring))
    xy = [(math.radians(p[0]) * R * math.cos(lat0), math.radians(p[1]) * R) for p in ring]
    a = sum(xy[i][0] * xy[i + 1][1] - xy[i + 1][0] * xy[i][1] for i in range(len(xy) - 1)) / 2
    return abs(a)

def centroid(ring):
    """Centre of the enclosed area (not the average of the corners, which leans towards whichever side has more of them)."""
    ox, oy = ring[0]; a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        x1, y1, x2, y2 = x1 - ox, y1 - oy, x2 - ox, y2 - oy      # work near zero so that small sites keep their precision
        cross = x1 * y2 - x2 * y1; a += cross; cx += (x1 + x2) * cross; cy += (y1 + y2) * cross
    if abs(a) < 1e-14:                                            # no area to weigh: fall back to the average corner
        pts = ring[:-1]; return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)
    return oy + cy / (3 * a), ox + cx / (3 * a)                   # lat, lon

def point_in_ring(lon, lat, ring):
    inside = False
    for i in range(len(ring) - 1):
        x1, y1 = ring[i]; x2, y2 = ring[i + 1]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1: inside = not inside
    return inside

def self_intersects(ring):
    def ccw(a, b, c): return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])
    segs = [(ring[i], ring[i + 1]) for i in range(len(ring) - 1)]
    for i in range(len(segs)):
        for j in range(i + 2, len(segs)):
            if i == 0 and j == len(segs) - 1: continue
            a, b = segs[i]; c, d = segs[j]
            if ccw(a, c, d) != ccw(b, c, d) and ccw(a, b, c) != ccw(a, b, d): return True
    return False


def parse_feature_collection(fc, levels, max_features=2000, max_points=200000):
    """GeoJSON FeatureCollection of Polygon / MultiPolygon features, each with properties.level in `levels`.
    Only outer rings are used; the number of polygons that had holes is returned so the caller can say so."""
    if not isinstance(fc, dict) or fc.get("type") != "FeatureCollection" or not isinstance(fc.get("features"), list): raise GeoError("expected a GeoJSON FeatureCollection")
    feats = fc["features"]
    if not feats: raise GeoError("the layer has no features")
    if len(feats) > max_features: raise GeoError(f"at most {max_features} features per layer")
    out = []; holes = 0; pts = 0
    for i, f in enumerate(feats):
        g = (f or {}).get("geometry") or {}; lvl = ((f or {}).get("properties") or {}).get("level")
        if lvl not in levels: raise GeoError(f"feature {i}: properties.level must be one of {list(levels)}")
        polys = [g.get("coordinates")] if g.get("type") == "Polygon" else g.get("coordinates") if g.get("type") == "MultiPolygon" else None
        if not polys: raise GeoError(f"feature {i}: geometry must be a Polygon or MultiPolygon")
        for poly in polys:
            if not isinstance(poly, list) or not poly: raise GeoError(f"feature {i}: empty polygon")
            holes += len(poly) - 1; ring = parse_ring(poly[0]); pts += len(ring)
            if pts > max_points: raise GeoError("layer is too large")
            out.append({"ring": ring, "level": lvl, "name": str(((f or {}).get("properties") or {}).get("name", ""))[:100]})
    return out, holes


def bbox(ring):
    xs = [p[0] for p in ring]; ys = [p[1] for p in ring]; return min(xs), min(ys), max(xs), max(ys)


def screen_site(site_ring, lon, lat, features, levels, grid=24):
    """Hazard level at a point and across the site footprint. Returns {point_level, share_by_level (fraction of the footprint), highest_level, method}.
    The footprint share is a regular-grid sample (grid x grid) of the site polygon, so it is an estimate of area share, not an exact overlay."""
    rank = {l: i for i, l in enumerate(levels)}
    def at(x, y):
        hits = [f["level"] for f in features if point_in_ring(x, y, f["ring"])]
        return max(hits, key=rank.get) if hits else None
    res = {"point_level": at(lon, lat) if lon is not None and lat is not None else None, "share_by_level": None, "covered_share": None, "highest_level": None, "method": "point-in-polygon at the registered coordinates"}
    hits = []
    if site_ring:
        x0, y0, x1, y1 = bbox(site_ring); n = 0; cnt = {}
        for i in range(grid):
            for j in range(grid):
                x = x0 + (i + .5) * (x1 - x0) / grid; y = y0 + (j + .5) * (y1 - y0) / grid
                if not point_in_ring(x, y, site_ring): continue
                n += 1; l = at(x, y)
                if l: cnt[l] = cnt.get(l, 0) + 1
        if n:
            res["share_by_level"] = {l: round(c / n, 3) for l, c in cnt.items()}; res["covered_share"] = round(sum(cnt.values()) / n, 3); hits = list(cnt)
            res["method"] += f"; footprint share from a {grid}x{grid} grid sample of the site boundary ({n} points inside)"
    if res["point_level"]: hits.append(res["point_level"])
    res["highest_level"] = max(hits, key=rank.get) if hits else None
    return res
