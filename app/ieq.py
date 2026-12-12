"""Indoor environmental quality (IEQ) sensor data: validation, limits, compliance and exceedance events."""
import datetime as dt, statistics
from .metering import MeterError, parse_ts

# kind -> (unit, plausible range, default (min, max) band, basis). Defaults are common guideline values, not a rating scheme's
# thresholds: set the limits your framework or standard requires per building with /buildings/{id}/ieq-limits.
KINDS = {
    "temperature": ("°C", (-40, 85), (20.0, 26.0), "typical comfort band for air-conditioned offices"),
    "humidity": ("%RH", (0, 100), (30.0, 60.0), "typical comfort band"),
    "co2": ("ppm", (250, 10000), (None, 1000.0), "common ventilation indicator (outdoor + ~600 ppm)"),
    "pm25": ("µg/m³", (0, 1000), (None, 35.0), "24 h guideline value used in many national standards"),
    "tvoc": ("ppb", (0, 60000), (None, 500.0), "indicative"),
    "illuminance": ("lux", (0, 200000), (300.0, None), "typical minimum for office work"),
    "noise": ("dB(A)", (20, 150), (None, 55.0), "indicative for offices"),
}


def check_value(kind, v):
    lo, hi = KINDS[kind][1]
    if v != v or v < lo or v > hi: raise MeterError(f"{v} is outside the plausible range {lo}..{hi} for {kind}")


def band(kind, override=None):
    d = KINDS[kind][2]
    return (override.min_value, override.max_value) if override else d


def inside(v, b): return (b[0] is None or v >= b[0]) and (b[1] is None or v <= b[1])


def percentile(vals, p):
    s = sorted(vals); k = (len(s) - 1) * p; f = int(k); c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def summarise(sensor, samples, b, hours=(0, 24), min_run=3):
    """samples: list of (ts, value) in time order. Occupied hours filter is UTC [from, to)."""
    rows = [(t, v) for t, v in samples if hours[0] <= int(t[11:13]) < hours[1]]
    if not rows: return dict(sensor_id=sensor.id, name=sensor.name, kind=sensor.kind, zone=sensor.zone, samples=0)
    vals = [v for _, v in rows]; ok = sum(1 for v in vals if inside(v, b)); events = []; run = []
    for t, v in rows + [(None, None)]:
        if t is not None and not inside(v, b): run.append((t, v)); continue
        if len(run) >= min_run:
            ex = max(run, key=lambda x: abs(x[1] - ((b[1] if b[1] is not None and x[1] > b[1] else b[0]) or 0)))
            events.append(dict(start=run[0][0], end=run[-1][0], samples=len(run), worst=round(ex[1], 2)))
        run = []
    return dict(sensor_id=sensor.id, name=sensor.name, kind=sensor.kind, zone=sensor.zone, floor=sensor.floor, unit=KINDS[sensor.kind][0], samples=len(vals),
                min=round(min(vals), 2), mean=round(statistics.fmean(vals), 2), p95=round(percentile(vals, 0.95), 2), max=round(max(vals), 2),
                within_limits_pct=round(ok / len(vals) * 100, 1), first=rows[0][0], last=rows[-1][0], exceedance_events=events[:50])
