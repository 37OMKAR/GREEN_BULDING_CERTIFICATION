"""Land use / land cover statistics from the Bhuvan API (NRSC, ISRO).

For an area of interest the service returns the area of each land-cover class, for one year of the 1:250,000 series (2004-05 to 2018-19) or from the
1:50,000 map. Two statistics services give the class at a single point (1:250,000) and the figures for a whole district (1:50,000). Access needs a token that
a registered user generates on the Bhuvan API page; it expires after about a day. It is used for the request and never stored.

Checked against the live service on 2026-12-25: single-year area, 1:50,000 area, point and district requests answered. Requests naming several years, or
'all', ended with an empty reply, so years are asked for one at a time. The yearly area answer writes the year as 2018-19, not 2018_19.

The maps are coarse: they describe the surroundings of a building, not the building's own plot. Terms of use have not been verified."""
from __future__ import annotations
import hashlib, html, json, logging, math, re, httpx
from .config import env

logging.getLogger("httpx").setLevel(logging.WARNING)     # httpx logs full request URLs at INFO level, and the token is part of Bhuvan's URL

BASE = env("BHUVAN_BASE", "https://bhuvan-app1.nrsc.gov.in/api")
DOC_PAGE = "https://bhuvan-app1.nrsc.gov.in/api/"
TERMS_NOTE = "Source: Bhuvan, NRSC/ISRO. Terms of use not yet verified by this platform; check them before reuse or publication."
YEARS = [f"{y}_{(y + 1) % 100:02d}" for y in range(2004, 2019)]
THEMES = {
    "250k": {"name": "Land use / land cover, 1:250,000 (yearly, 2004-05 to 2018-19)", "path": "lulc250k/curl_lulc250k.php", "scale": "1:250,000", "token_env": "BHUVAN_TOKEN_LULC_250K"},
    "50k": {"name": "Land use / land cover, 1:50,000", "path": "lulc/curl_aoi.php", "scale": "1:50,000", "token_env": "BHUVAN_TOKEN_LULC_50K"},
}
THEMES["point"] = {"name": "Land-cover class at the building, 1:250,000", "scale": "1:250,000", "token_env": "BHUVAN_TOKEN_LULC_STATS"}
THEMES["district"] = {"name": "Figures for a whole district, 1:50,000", "scale": "1:50,000", "token_env": "BHUVAN_TOKEN_LULC_STATS"}
AREA_THEMES = ("250k", "50k")     # the only ones that describe a building's surroundings
POINT_PATH, DISTRICT_PATH = "lulc250k/curl_lulc250k_point.php", "lulc/curljson.php"
DISTRICT_YEARS = {"1112": "2011-12", "0506": "2005-06"}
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
        try: out.append({"year": str(r["Year"]).strip().replace("-", "_"), "class": str(r["LULC Description"]).strip()[:80], "area": _num(r["Area in Sq. Km"])})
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


def _ask(path, params, get):
    j = (get or http_get)(f"{BASE}/{path}", params)
    if isinstance(j, dict) and j.get("error"):
        if j["error"] == "invalid_token": raise BhuvanError("Bhuvan rejected the token (tokens expire after about a day)")
        if j["error"] == "insufficient_scope": raise BhuvanError("this token is for a different Bhuvan service: generate one for the service you chose")
        raise BhuvanError(f"Bhuvan returned an error: {str(j['error'])[:60]}")
    return j


def fetch(theme: str, ring, year: str, token: str, get=None):
    """Area of each class inside `ring`. Returns (rows, raw answers). For the 250k series `year` is one of YEARS, or 'all' / 'compare' for the first and last year."""
    t = THEMES[theme]
    if theme == "50k":
        j = _ask(t["path"], {"geom": wkt(ring), "token": token}, get); return parse_50k(j), j
    years = [YEARS[0], YEARS[-1]] if year in ("all", "compare") else [year]
    rows, raw = [], []
    for y in years:
        j = _ask(t["path"], {"polygon": wkt(ring), "year": y, "option": "json", "token": token}, get); raw.append(j); rows += parse_250k(j)
    return rows, raw


def fetch_point(lat: float, lon: float, year: str, token: str, get=None):
    """The 1:250,000 land-cover class at one point for one year. Returns (description or None, raw answer)."""
    j = _ask(POINT_PATH, {"lon": round(lon, 5), "lat": round(lat, 5), "year": year, "token": token}, get)
    if j in (None, []): return None, j
    try: return str(j[0]["Description"]).strip()[:80] or None, j
    except (KeyError, IndexError, TypeError): raise BhuvanError("unexpected answer from Bhuvan")


def fetch_district(distcode: str, year: str, token: str, get=None):
    """1:50,000 class areas for a whole district (4-digit Bhuvan district code). Returns (district name, rows, raw answer)."""
    if not (distcode.isdigit() and len(distcode) == 4): raise BhuvanError("the district code is four digits")
    if year not in DISTRICT_YEARS: raise BhuvanError(f"district figures exist for {', '.join(DISTRICT_YEARS)}")
    j = _ask(DISTRICT_PATH, {"distcode": distcode, "year": year, "token": token}, get)
    if not isinstance(j, dict) or "name" not in j: raise BhuvanError("Bhuvan has no figures for that district code")
    rows = [{"year": year, "class": CLASS_50K[c], "code": c, "area": _num(j[c])} for c in CLASS_50K if c in j]
    return str(j["name"]).strip()[:80], [r for r in rows if r["area"] > 0], j


def parse_districts(page: str):
    """The API's public district-code table: name and four-digit code. The first two digits are the state, so names that repeat stay distinct by code."""
    found = re.findall(r"<tr>\s*<td>([^<]+)</td>\s*<td>\s*(\d{4})\s*</td>\s*</tr>", page)
    return sorted(({"code": c, "name": html.unescape(n).strip()[:80]} for n, c in found), key=lambda d: (d["name"].lower(), d["code"]))


def http_text(url):
    try:
        r = httpx.get(url, timeout=60.0); r.raise_for_status(); return r.text
    except httpx.HTTPError as e: raise BhuvanError(f"could not read the district list from Bhuvan ({type(e).__name__})")


_districts: list = []
def districts(get_text=None):
    """Fetched once per process; needs no token and sends nothing about any building."""
    if not _districts:
        found = parse_districts((get_text or http_text)(f"{BASE}/get/getdistcode.php"))
        if not found: raise BhuvanError("Bhuvan's district list could not be read")
        _districts.extend(found)
    return _districts


def digest(obj): return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()
