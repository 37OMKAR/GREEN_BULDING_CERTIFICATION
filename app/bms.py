"""Point mapping for building-management-system feeds (BACnet, Modbus, MQTT).

A *point* says: this field-bus object (for BACnet: device instance + object type + object instance) feeds this meter or sensor, in this source unit,
polled this often, and is plausible only within this range. A gateway reads the point list from the platform, polls the devices, applies `convert`
and posts through the existing per-building ingest endpoints. Pure functions here; nothing in this module talks to a network."""
from __future__ import annotations
import datetime as dt, math

PROTOCOLS = ("bacnet", "modbus", "mqtt")
BACNET_TYPES = ("analog-input", "analog-value", "analog-output", "accumulator", "multi-state-input", "pulse-converter")
TARGETS = ("meter", "sensor")
# source unit -> (platform unit, factor, offset): platform = source * factor + offset
UNITS = {
    "kwh": ("kWh", 1.0, 0.0), "wh": ("kWh", 0.001, 0.0), "mwh": ("kWh", 1000.0, 0.0), "kw": ("kW", 1.0, 0.0), "w": ("kW", 0.001, 0.0),
    "kl": ("kL", 1.0, 0.0), "l": ("kL", 0.001, 0.0), "m3": ("kL", 1.0, 0.0), "litres": ("kL", 0.001, 0.0),
    "degc": ("degC", 1.0, 0.0), "degf": ("degC", 5 / 9, -32 * 5 / 9), "k": ("degC", 1.0, -273.15),
    "percent": ("%", 1.0, 0.0), "ppm": ("ppm", 1.0, 0.0), "ugm3": ("ug/m3", 1.0, 0.0), "lux": ("lux", 1.0, 0.0),
}
STALE_FACTOR = 3          # a point is stale after this many poll intervals without a value


class BmsError(ValueError): pass


def unit_key(u): return (u or "").strip().lower().replace("°", "deg").replace("µ", "u").replace("³", "3").replace(" ", "")


def validate_point(d):
    if d.get("protocol") not in PROTOCOLS: raise BmsError(f"protocol must be one of {PROTOCOLS}")
    if d.get("target_kind") not in TARGETS: raise BmsError(f"target_kind must be one of {TARGETS}")
    if len((d.get("name") or "").strip()) < 2: raise BmsError("name the point (at least 2 characters)")
    if d["protocol"] == "bacnet":
        if d.get("object_type") not in BACNET_TYPES: raise BmsError(f"BACnet object_type must be one of {BACNET_TYPES}")
        for k in ("device_id", "object_instance"):
            v = d.get(k)
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 4194302: raise BmsError(f"{k} must be a whole number 0 to 4194302 (BACnet instance range)")
    if unit_key(d.get("source_unit")) not in UNITS: raise BmsError(f"source_unit {d.get('source_unit')!r} is not known; known: {sorted(UNITS)}")
    ps = d.get("poll_seconds", 300)
    if isinstance(ps, bool) or not isinstance(ps, int) or not 5 <= ps <= 86400: raise BmsError("poll_seconds must be 5 to 86400")
    lo, hi = d.get("min_valid"), d.get("max_valid")
    for v in (lo, hi):
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)): raise BmsError("min_valid / max_valid must be numbers")
    if lo is not None and hi is not None and lo >= hi: raise BmsError("min_valid must be below max_valid")


def convert(source_unit, raw):
    """Value in the platform's unit. Raises BmsError for non-numbers (BACnet can return None, strings, NaN)."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw): raise BmsError(f"point returned a non-numeric value {raw!r}")
    u, f, o = UNITS[unit_key(source_unit)]
    return raw * f + o


def plausible(value, lo, hi):
    return (lo is None or value >= lo) and (hi is None or value <= hi)


def point_state(active, poll_seconds, last_ts, now, last_value=None, lo=None, hi=None):
    """ok | stale | no_data | out_of_range | disabled"""
    if not active: return "disabled"
    if last_ts is None: return "no_data"
    age = (now - dt.datetime.fromisoformat(last_ts)).total_seconds()
    if age > poll_seconds * STALE_FACTOR: return "stale"
    if last_value is not None and not plausible(last_value, lo, hi): return "out_of_range"
    return "ok"


def summarise(states):
    n = len(states)
    c = {k: sum(1 for s in states if s == k) for k in ("ok", "stale", "no_data", "out_of_range", "disabled")}
    live = n - c["disabled"]
    return {"points": n, **c, "healthy_pct": round(100 * c["ok"] / live, 0) if live else None,
            "status": "no points" if not live else "healthy" if c["ok"] == live else "degraded" if c["ok"] else "offline"}


def collect(points, read, now=None):
    """Poll every point once. `read(point) -> raw value` is supplied by the gateway (BACnet, Modbus ...); it may raise.
    Returns (meter_samples, sensor_samples, problems). A reading that is not a number, or is outside the point's plausible range, is dropped and
    reported, never stored. Meter and sensor samples use the shapes of /ingest/samples and /ingest/ieq."""
    ts = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%dT%H:%M:%S"); meters, sensors, problems = [], [], []
    for p in points:
        try:
            v = convert(p["source_unit"], read(p))
            if not plausible(v, p.get("min_valid"), p.get("max_valid")): raise BmsError(f"value {round(v, 3)} is outside the plausible range [{p.get('min_valid')}, {p.get('max_valid')}]")
        except Exception as e:      # a device that times out or answers nonsense must not stop the other points
            problems.append({"point": p["name"], "error": str(e)}); continue
        if p["target_kind"] == "meter": meters.append({"meter": p["target_id"], "ts": ts, "value": v})
        else: sensors.append({"sensor": p["target_id"], "ts": ts, "value": v})
    return meters, sensors, problems
