"""Minimal geometry helpers (no external deps). Area uses a local equirectangular projection: adequate for site-scale polygons."""
import math
R = 6371008.8
class GeoError(ValueError): pass

def parse_ring(coords):
    """coords: [[lon, lat], ...] closed or open. Returns closed ring."""
    if not isinstance(coords, list) or len(coords) < 3: raise GeoError("polygon needs at least 3 points")
    for p in coords:
        if len(p) != 2 or not (-180 <= p[0] <= 180) or not (-90 <= p[1] <= 90): raise GeoError(f"invalid coordinate {p} (expected [lon, lat])")
    ring = [list(map(float, p)) for p in coords]
    if ring[0] != ring[-1]: ring.append(ring[0])
    if len(ring) < 4: raise GeoError("polygon needs at least 3 distinct points")
    return ring

def area_m2(ring):
    lat0 = math.radians(sum(p[1] for p in ring) / len(ring))
    xy = [(math.radians(p[0]) * R * math.cos(lat0), math.radians(p[1]) * R) for p in ring]
    a = sum(xy[i][0] * xy[i + 1][1] - xy[i + 1][0] * xy[i][1] for i in range(len(xy) - 1)) / 2
    return abs(a)

def centroid(ring):
    pts = ring[:-1]
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)  # lat, lon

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
