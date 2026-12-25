"""Read the building structure out of an IFC (STEP) file: storeys with elevation, spaces with floor areas, site coordinates.

Deliberately small: it understands IfcBuilding, IfcBuildingStorey, IfcSpace, IfcSite, IfcRelContainedInSpatialStructure / IfcRelAggregates,
IfcRelDefinesByProperties and IfcElementQuantity/IfcQuantityArea (GrossFloorArea, NetFloorArea). It returns a PREVIEW the user confirms; it never
writes anything itself. IFC4 and IFC2X3 text files only (no zipped .ifczip, no XML)."""
from __future__ import annotations
import re
from . import finite

MAX_BYTES = 40_000_000


class IfcError(Exception): pass


def _split_args(s: str):
    """Split a STEP argument string on top-level commas, keeping nested (...) and '...' strings intact."""
    out, depth, cur, q = [], 0, [], False; i = 0
    while i < len(s):
        ch = s[i]
        if q:
            cur.append(ch)
            if ch == "'":
                if i + 1 < len(s) and s[i + 1] == "'": cur.append("'"); i += 1
                else: q = False
        elif ch == "'": q = True; cur.append(ch)
        elif ch == "(": depth += 1; cur.append(ch)
        elif ch == ")": depth -= 1; cur.append(ch)
        elif ch == "," and depth == 0: out.append("".join(cur).strip()); cur = []
        else: cur.append(ch)
        i += 1
    out.append("".join(cur).strip()); return out


def _str(a):
    a = a.strip()
    return a[1:-1].replace("''", "'") if len(a) >= 2 and a[0] == a[-1] == "'" else None


def _refs(a): return [int(x) for x in re.findall(r"#(\d+)", a)]


def _num(a):
    m = re.search(r"-?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?", a or ""); v = float(m.group()) if m else None; return v if v is not None and finite.ok(v) else None


def parse_entities(text: str):
    ents = {}
    for m in re.finditer(r"#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*?)\)\s*;", text, re.S):
        ents[int(m.group(1))] = (m.group(2).upper(), m.group(3))
    return ents


def _angle(a):
    """IfcCompoundPlaneAngleMeasure (deg, min, sec[, millionths]) -> decimal degrees."""
    p = [float(x) for x in re.findall(r"-?\d+", a)]
    if not p: return None
    sign = -1 if any(x < 0 for x in p) else 1
    v = abs(p[0]) + (abs(p[1]) / 60 if len(p) > 1 else 0) + (abs(p[2]) / 3600 if len(p) > 2 else 0) + (abs(p[3]) / 3600e6 if len(p) > 3 else 0)
    return round(sign * v, 6)


def read(data: bytes):
    if len(data) > MAX_BYTES: raise IfcError("file too large (40 MB limit)")
    try: text = data.decode("utf-8", "ignore")
    except Exception: raise IfcError("not a text IFC file")
    if "ISO-10303-21" not in text[:200] or "DATA;" not in text: raise IfcError("this is not an IFC (STEP) text file")
    ents = parse_entities(text)
    if not ents: raise IfcError("no entities found")
    schema = (re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", text) or [None, None])[1]
    storeys, spaces, sites, buildings = {}, {}, [], []
    for i, (t, a) in ents.items():
        args = _split_args(a)
        if t == "IFCBUILDINGSTOREY": storeys[i] = dict(name=_str(args[2]) or _str(args[7]) if len(args) > 7 else _str(args[2]), elevation=_num(args[9]) if len(args) > 9 else None, spaces=[], area=0.0)
        elif t == "IFCSPACE": spaces[i] = dict(name=_str(args[2]) if len(args) > 2 else None, long_name=_str(args[7]) if len(args) > 7 else None, area=None)
        elif t == "IFCSITE": sites.append(dict(name=_str(args[2]), lat=_angle(args[9]) if len(args) > 9 else None, lon=_angle(args[10]) if len(args) > 10 else None))
        elif t == "IFCBUILDING": buildings.append(dict(name=_str(args[2])))
    # space -> storey (contained in, or aggregated by)
    parent = {}
    for i, (t, a) in ents.items():
        if t == "IFCRELCONTAINEDINSPATIALSTRUCTURE":
            args = _split_args(a); elems = _refs(args[4]) if len(args) > 4 else []; st = _refs(args[5])[0] if len(args) > 5 and _refs(args[5]) else None
            for e in elems: parent[e] = st
        elif t == "IFCRELAGGREGATES":
            args = _split_args(a); whole = _refs(args[4])[0] if len(args) > 4 and _refs(args[4]) else None
            for e in (_refs(args[5]) if len(args) > 5 else []): parent[e] = whole
    # quantities: IfcElementQuantity -> IfcQuantityArea
    qareas = {}
    for i, (t, a) in ents.items():
        if t == "IFCQUANTITYAREA":
            args = _split_args(a); qareas[i] = (_str(args[0]), _num(args[3]) if len(args) > 3 else None)
    elem_q = {}
    for i, (t, a) in ents.items():
        if t == "IFCELEMENTQUANTITY":
            args = _split_args(a); elem_q[i] = [qareas[r] for r in (_refs(args[5]) if len(args) > 5 else []) if r in qareas]
    for i, (t, a) in ents.items():
        if t == "IFCRELDEFINESBYPROPERTIES":
            args = _split_args(a); objs = _refs(args[4]) if len(args) > 4 else []; defn = _refs(args[5])[0] if len(args) > 5 and _refs(args[5]) else None
            for q_name, val in elem_q.get(defn, []):
                if val is None or (q_name or "").lower() not in ("grossfloorarea", "netfloorarea"): continue
                for o in objs:
                    if o in spaces and (spaces[o]["area"] is None or (q_name or "").lower() == "grossfloorarea"): spaces[o]["area"] = val
    for sid, sp in spaces.items():
        st = parent.get(sid)
        while st is not None and st not in storeys: st = parent.get(st)
        if st in storeys and sp["area"]: storeys[st]["area"] += sp["area"]; storeys[st]["spaces"].append(sid)
    floors = sorted([dict(label=v["name"] or f"Storey #{k}", elevation_m=v["elevation"], area_m2=round(v["area"], 1) if v["area"] else None, spaces=len(v["spaces"])) for k, v in storeys.items()],
                    key=lambda f: (f["elevation_m"] is None, f["elevation_m"] if f["elevation_m"] is not None else 0))
    for n, f in enumerate(floors): f["level"] = n          # ground-most storey first; the person can renumber when applying
    return dict(schema=schema, entities=len(ents), building=(buildings[0]["name"] if buildings else None), site=(sites[0] if sites else None), floors=floors,
                spaces=len(spaces), spaces_with_area=sum(1 for s in spaces.values() if s["area"]),
                notes=[n for n in (None if floors else "no storeys found", None if any(f["area_m2"] for f in floors) else "no floor areas found (the model has no GrossFloorArea/NetFloorArea quantities)") if n])
