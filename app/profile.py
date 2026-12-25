"""Building profile validation and completeness (pure functions)."""
import datetime as dt, re
from . import finite

CLIMATE_ZONES = ("Composite", "Hot and Dry", "Warm and Humid", "Moderate", "Cold")   # climate classes used in Indian building codes
OWNERSHIP = ("private", "government", "public_private", "cooperative", "trust", "other")
STAGES = ("pre_design", "design", "construction", "operation")
CATEGORIES_HINT = ("commercial", "residential", "industrial", "healthcare", "institutional", "data_centre", "mixed_use")
SYSTEM_KEYS = {"hvac": str, "lighting": str, "water_supply": str, "stp": str, "rainwater_harvesting": bool, "solar_kwp": (int, float),
               "lifts": int, "bms": bool, "dg_kva": (int, float), "refrigerant": str}
PROFILE_FIELDS = ("name", "category", "lat", "lon", "built_up_area", "floors", "ownership_type", "developer_name", "address", "city", "state", "pin_code",
                  "climate_zone", "plot_area", "carpet_area", "height_m", "construction_year", "occupancy_capacity", "systems")
EDITABLE = set(PROFILE_FIELDS) | {"use_type", "district", "country", "elevation_m", "basement_area", "basement_levels"}

class ProfileError(ValueError): pass

REQUIRED = ("name", "category", "lat", "lon", "built_up_area", "floors")   # set at registration; maps, scoring and reports rely on them

def validate(d, current=None):
    """Validate a dict of fields (partial allowed). `current` supplies existing values for cross-field checks."""
    cur = dict(current or {}); cur.update(d)
    for k in REQUIRED:
        if k in d and d[k] is None: raise ProfileError(f"{k} cannot be empty")
    def num(k, lo=None, hi=None, strict=False):
        v = d.get(k)
        if v is None: return
        if isinstance(v, bool) or not isinstance(v, (int, float)): raise ProfileError(f"{k} must be a number")
        if not finite.ok(v): raise ProfileError(f"{k} must be a finite number")
        if lo is not None and (v <= lo if strict else v < lo): raise ProfileError(f"{k} must be {'>' if strict else '>='} {lo}")
        if hi is not None and v > hi: raise ProfileError(f"{k} must be <= {hi}")
    num("lat", -90, 90); num("lon", -180, 180); num("built_up_area", 0, strict=True); num("plot_area", 0, strict=True)
    num("carpet_area", 0, strict=True); num("basement_area", 0); num("height_m", 0, 1000, strict=True); num("elevation_m", -500, 9000)
    num("floors", 1, 300); num("basement_levels", 0, 20); num("occupancy_capacity", 0, 1_000_000)
    if cur.get("carpet_area") and cur.get("built_up_area") and cur["carpet_area"] > cur["built_up_area"]: raise ProfileError("carpet_area cannot exceed built_up_area")
    if "construction_year" in d and d["construction_year"] is not None:
        y = d["construction_year"]
        if not isinstance(y, int) or isinstance(y, bool) or y < 1800 or y > dt.date.today().year + 10: raise ProfileError("construction_year is out of range")
    if d.get("pin_code") is not None and (cur.get("country") or "IN") == "IN" and not re.fullmatch(r"[1-9][0-9]{5}", str(d["pin_code"])): raise ProfileError("pin_code must be a 6-digit Indian PIN code")
    if d.get("climate_zone") is not None and d["climate_zone"] not in CLIMATE_ZONES: raise ProfileError(f"climate_zone must be one of {CLIMATE_ZONES}")
    if d.get("ownership_type") is not None and d["ownership_type"] not in OWNERSHIP: raise ProfileError(f"ownership_type must be one of {OWNERSHIP}")
    if d.get("stage") is not None and d["stage"] not in STAGES: raise ProfileError(f"stage must be one of {STAGES}")
    for k in ("name", "category"):
        if k in d and (not isinstance(d[k], str) or not d[k].strip()): raise ProfileError(f"{k} cannot be empty")
    if d.get("systems") is not None:
        if not isinstance(d["systems"], dict): raise ProfileError("systems must be an object")
        for k, v in d["systems"].items():
            if k not in SYSTEM_KEYS: raise ProfileError(f"unknown system '{k}' (allowed: {sorted(SYSTEM_KEYS)})")
            t = SYSTEM_KEYS[k]
            if t is bool: ok = isinstance(v, bool)
            elif t is str: ok = isinstance(v, str)
            else: ok = isinstance(v, t) and not isinstance(v, bool)    # numbers: bool is not a number here
            if not ok: raise ProfileError(f"system '{k}' has the wrong type")
            if t not in (bool, str) and v < 0: raise ProfileError(f"system '{k}' cannot be negative")

def completeness(b):
    """b: dict of building fields. Returns (percent, missing list)."""
    missing = []
    for f in PROFILE_FIELDS:
        v = b.get(f)
        if v is None or v == "" or v == {}: missing.append(f)
    pct = round(100 * (len(PROFILE_FIELDS) - len(missing)) / len(PROFILE_FIELDS))
    return pct, missing

def metres(lat1, lon1, lat2, lon2):
    import math
    p = math.pi / 180; dy = (lat2 - lat1) * 111_320; dx = (lon2 - lon1) * 111_320 * math.cos((lat1 + lat2) / 2 * p)
    return math.hypot(dx, dy)
