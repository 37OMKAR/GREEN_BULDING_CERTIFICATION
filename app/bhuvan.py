"""Land use / land cover statistics from the Bhuvan API (NRSC, ISRO).

For an area of interest the service returns the area of each land-cover class: a yearly series at 1:250,000 (2004-05 to 2018-19) or one set of figures at
1:50,000. Access needs a per-theme token that a registered user generates on the Bhuvan API page; it expires after about a day. The token is used for the
one request and never stored. Request formats follow the API's own documentation pages. The answer to a REAL token has not been seen from this build
environment (only the rejection of a dummy token), so the parsers follow the documented samples and need confirming with a real token.

The maps are coarse: they describe the surroundings of a building, not the building's own plot. Terms of use have not been verified."""
from __future__ import annotations
import hashlib, json, logging, math, os, httpx

logging.getLogger("httpx").setLevel(logging.WARNING)     # httpx logs full request URLs at INFO level, and the token is part of Bhuvan's URL

BASE = os.environ.get("BHUVAN_BASE", "https://bhuvan-app1.nrsc.gov.in/api")
DOC_PAGE = "https://bhuvan-app1.nrsc.gov.in/api/"
TERMS_NOTE = "Source: Bhuvan, NRSC/ISRO. Terms of use not yet verified by this platform; check them before reuse or publication."
YEARS = [f"{y}_{(y + 1) % 100:02d}" for y in range(2004, 2019)]
THEMES = {
    "250k": {"name": "Land use / land cover, 1:250,000 (yearly, 2004-05 to 2018-19)", "path": "lulc250k/curl_lulc250k.php", "scale": "1:250,000", "token_env": "BHUVAN_TOKEN_LULC_250K"},
    "50k": {"name": "Land use / land cover, 1:50,000", "path": "lulc/curl_aoi.php", "scale": "1:50,000", "token_env": "BHUVAN_TOKEN_LULC_50K"},
}
MIN_RADIUS_M, MAX_RADIUS_M = 250, 5000
CLASS_50K = {   # from the API's own class table
    "l01": "Built-up, urban", "l02": "Built-up, rural", "l03": "Built-up, mining", "l04": "Agriculture, crop land", "l05": "Agriculture, plantation", "l06": "Agriculture, fallow",
    "l07": "Agriculture, current shifting cultivation", "l08": "Forest, evergreen / semi-evergreen", "l09": "Forest, deciduous", "l10": "Forest, forest plantation", "l11": "Forest, scrub",
    "l12": "Forest, swamp / mangroves", "l13": "Grass / grazing", "l14": "Wasteland, salt affected", "l15": "Wasteland, gullied / ravinous", "l16": "Wasteland, scrub land",
    "l17": "Wasteland, sandy", "l18": "Wasteland, barren rocky", "l19": "Wasteland, rann", "l20": "Inland wetland", "l21": "Coastal wetland", "l22": "River / stream / canals",
    "l23": "Reservoir / lakes / ponds", "l24": "Snow and glacier",
}
GROUPS = ("built_up", "trees_and_grass", "crops_and_fallow", "water_and_wetland", "barren_and_waste", "snow", "other")


class BhuvanError(Exception): pass


def group_of(name: str) -> str:
    n = name.lower()
    if "built" in n: return "built_up"
    if "snow" in n or "glacier" in n: return "snow"
    if "water" in n or "wetland" in n or "river" in n or "reservoir" in n: return "water_and_wetland"
    if "forest" in n or "plantation" in n or "grass" in n or "mangrove" in n or "swamp" in n: return "trees_and_grass"
    if "waste" in n or "barren" in n or n.startswith("rann") or "sandy" in n or "salt" in n: return "barren_and_waste"
    if "crop" in n or "fallow" in n or "cultivation" in n or "agri" in n: return "crops_and_fallow"
    return "other"


def circle(lat: float, lon: float, radius_m: float, points: int = 24):
    """A ring of [lon, lat] points approximating a circle: good enough for a few kilometres."""
    dlat = radius_m / 111320.0; dlon = radius_m / (111320.0 * max(0.1, math.cos(math.radians(lat))))
    ring = [[round(lon + dlon * math.cos(2 * math.pi * i / points), 6), round(lat + dlat * math.sin(2 * math.pi * i / points), 6)] for i in range(points)]
    return ring + [ring[0]]


def wkt(ring) -> str:
    r = [list(p) for p in ring]
    if r[0] != r[-1]: r.append(r[0])
    return "POLYGON((" + ",".join(f"{p[0]:.6f} {p[1]:.6f}" for p in r) + "))"


def http_get(url, params):
    """Errors name the failure only: the request URL holds the token and must never reach a message or a log."""
    try:
        r = httpx.get(url, params=params, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=90.0); r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e: raise BhuvanError(f"could not read an answer from Bhuvan ({type(e).__name__})")


def _num(v):
    try: x = float(str(v).strip())
    except ValueError: raise BhuvanError("unexpected answer from Bhuvan: an area is not a number")
    if not math.isfinite(x) or x < 0: raise BhuvanError("unexpected answer from Bhuvan: an area is not a positive number")
    return x


def parse_250k(j):
    if not isinstance(j, list): raise BhuvanError("unexpected answer from Bhuvan")
    out = []
    for r in j:
        try: out.append({"year": str(r["Year"]).strip(), "class": str(r["LULC Description"]).strip()[:80], "area": _num(r["Area in Sq. Km"])})
        except (KeyError, TypeError): raise BhuvanError("unexpected answer from Bhuvan")
    return out


def parse_50k(j):
    """One object per state, with class codes as keys (the API quotes them, e.g. \"'l01'\"). Areas of one class are added across states."""
    if j is None: return []
    if not isinstance(j, list) or not all(isinstance(r, dict) for r in j): raise BhuvanError("unexpected answer from Bhuvan")
    acc = {}
    for r in j:
        for k, v in r.items():
            code = str(k).strip().strip("'\"").lower()
            if code in CLASS_50K: acc[code] = acc.get(code, 0.0) + _num(v)
    return [{"year": None, "class": CLASS_50K[c], "code": c, "area": a} for c, a in sorted(acc.items())]


def summarise(rows):
    """Share of each group per year, and the change in percentage points between the first and last year. Shares do not depend on the unit."""
    years = {}
    for r in rows: g = years.setdefault(r["year"] or "", {}); g[group_of(r["class"])] = g.get(group_of(r["class"]), 0.0) + r["area"]
    out = {}
    for y, g in sorted(years.items()):
        total = sum(g.values())
        if total > 0: out[y] = {k: round(100 * g.get(k, 0.0) / total, 1) for k in GROUPS}
    if not out: return {"years": [], "shares": {}, "latest": None, "change": None}
    ys = list(out)
    change = {"from": ys[0], "to": ys[-1], "points": {k: round(out[ys[-1]][k] - out[ys[0]][k], 1) for k in GROUPS}} if len(ys) > 1 else None
    return {"years": ys, "shares": out, "latest": {"year": ys[-1] or None, "shares": out[ys[-1]]}, "change": change}


def fetch(theme: str, ring, year: str, token: str, get=None):
    """Returns (rows, raw answer). `year` applies to the 250k theme only ('all' or one of YEARS)."""
    t = THEMES[theme]; url = f"{BASE}/{t['path']}"
    params = {"polygon": wkt(ring), "year": year, "option": "json", "token": token} if theme == "250k" else {"geom": wkt(ring), "token": token}
    j = (get or http_get)(url, params)
    if isinstance(j, dict) and j.get("error"):
        raise BhuvanError("Bhuvan rejected the token (tokens are per theme and expire after about a day)" if j["error"] == "invalid_token" else f"Bhuvan returned an error: {str(j['error'])[:60]}")
    rows = parse_250k(j) if theme == "250k" else parse_50k(j)
    return rows, j


def digest(obj): return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()
