"""Utility meter data: validation, calendar-month allocation, coverage, anomalies and annual indicators."""
import csv, datetime as dt, io, statistics

KINDS = {"electricity": "kWh", "solar": "kWh", "gas": "kWh", "water": "kL", "recycled_water": "kL"}
QUALITY = ("actual", "estimated")


class MeterError(ValueError): pass


def d(x):
    try: return dt.date.fromisoformat(str(x))
    except Exception: raise MeterError(f"invalid date {x!r}; use YYYY-MM-DD")


def check_reading(r):
    s, e = d(r.get("period_start")), d(r.get("period_end"))
    if e < s: raise MeterError("period_end is before period_start")
    if (e - s).days > 400: raise MeterError("a reading cannot span more than 400 days")
    if e > dt.date.today() + dt.timedelta(days=1): raise MeterError("period_end is in the future")
    try: v = float(r.get("value"))
    except Exception: raise MeterError("value must be a number")
    if v < 0 or v != v or v == float("inf"): raise MeterError("value must be zero or more")
    q = r.get("quality") or "actual"
    if q not in QUALITY: raise MeterError("quality must be actual or estimated")
    return dict(period_start=s.isoformat(), period_end=e.isoformat(), value=v, quality=q, note=(r.get("note") or None))


def parse_csv(text):
    rd = csv.DictReader(io.StringIO(text.strip()))
    need = {"period_start", "period_end", "value"}
    if not rd.fieldnames or not need <= {f.strip() for f in rd.fieldnames}: raise MeterError("CSV needs columns period_start, period_end, value (optional quality, note)")
    out = []
    for n, row in enumerate(rd, start=2):
        row = {k.strip(): (v or "").strip() for k, v in row.items() if k}
        try: out.append(check_reading(row))
        except MeterError as e: raise MeterError(f"line {n}: {e}")
    if not out: raise MeterError("CSV has no rows")
    return out


def overlaps(new, existing):
    """new: list of validated dicts, existing: list of (start,end) ISO strings. Returns a message or None."""
    spans = [(a, b) for a, b in existing]
    for r in new:
        for a, b in spans:
            if r["period_start"] <= b and r["period_end"] >= a: return f"{r['period_start']}..{r['period_end']} overlaps an existing reading {a}..{b}"
        spans.append((r["period_start"], r["period_end"]))
    return None


def _days(s, e): return (e - s).days + 1


def allocate(readings, start, end):
    """Spread each reading evenly over its days; return {(year,month): value} and the set of covered dates inside [start,end]."""
    months = {}; covered = set()
    for r in readings:
        s, e = d(r.period_start), d(r.period_end); per = r.value / _days(s, e); day = max(s, start)
        while day <= min(e, end):
            k = (day.year, day.month); months[k] = months.get(k, 0) + per; covered.add(day); day += dt.timedelta(days=1)
    return months, covered


def summarise(meters, readings_by_meter, months=12):
    """meters: Meter rows; returns the consumption summary for the 12 months ending at the latest reading."""
    latest = [max(d(r.period_end) for r in rs) for rs in readings_by_meter.values() if rs]
    if not latest: return dict(window=None, kinds={}, indicators={}, notes=["no readings yet"])
    end = max(latest)
    # window = the last `months` whole-or-partial calendar months ending at `end`
    y, m = end.year, end.month - (months - 1)
    while m < 1: m += 12; y -= 1
    start = dt.date(y, m, 1); span = (end - start).days + 1
    kinds = {}
    for k in KINDS:
        ms = [x for x in meters if x.kind == k and x.active]
        if not ms: continue
        total = {}; cov = []
        for mt in ms:
            alloc, covered = allocate(readings_by_meter.get(mt.id, []), start, end)
            for key, v in alloc.items(): total[key] = total.get(key, 0) + v
            cov.append(len(covered) / span)
        series = []; yy, mm = start.year, start.month
        while (yy, mm) <= (end.year, end.month):
            series.append(dict(month=f"{yy}-{mm:02d}", value=round(total.get((yy, mm), 0), 2)))
            mm += 1
            if mm > 12: mm = 1; yy += 1
        vals = [x["value"] for x in series if x["value"] > 0]
        anomalies = []
        if len(vals) >= 4:
            med = statistics.median(vals)
            for x in series[1:-1]:      # first and last months are usually partial
                if x["value"] > 2 * med: anomalies.append(dict(month=x["month"], kind="spike", value=x["value"], median=round(med, 2)))
                elif 0 < x["value"] < 0.3 * med: anomalies.append(dict(month=x["month"], kind="drop", value=x["value"], median=round(med, 2)))
        gaps = [x["month"] for x in series if x["value"] == 0]
        est = sum(1 for mt in ms for r in readings_by_meter.get(mt.id, []) if r.quality == "estimated")
        kinds[k] = dict(unit=KINDS[k], total=round(sum(total.values()), 2), coverage=round(sum(cov) / len(cov), 3), meters=len(ms), series=series,
                        gap_months=gaps, anomalies=anomalies, estimated_readings=est)
    notes = []
    for k, v in kinds.items():
        if v["coverage"] < 0.9: notes.append(f"{k}: only {round(v['coverage']*100)}% of the {span} days are covered")
        if v["anomalies"]: notes.append(f"{k}: {len(v['anomalies'])} unusual month(s)")
    return dict(window=dict(start=start.isoformat(), end=end.isoformat(), days=span), kinds=kinds, notes=notes)


def indicators(summary, area_m2, min_cov=0.9):
    """Annual measured indicators, only from kinds with enough coverage. Annualised to 365 days. Returns {name: (inputs dict)}."""
    out = {}
    if not summary.get("window") or not area_m2: return out
    days = summary["window"]["days"]; K = summary["kinds"]
    ann = lambda k: K[k]["total"] * 365 / days
    energy_kinds = [k for k in ("electricity", "solar", "gas") if k in K]
    if "electricity" in K and K["electricity"]["coverage"] >= min_cov and all(K[k]["coverage"] >= min_cov for k in energy_kinds):
        total = sum(ann(k) for k in energy_kinds)
        out["eui"] = dict(annual_kwh=round(total, 1), area_m2=area_m2)
        if "solar" in K and total > 0: out["renewable_share"] = dict(renewable_kwh=round(min(ann("solar"), total), 1), total_kwh=round(total, 1))
    if "water" in K and K["water"]["coverage"] >= min_cov:
        out["water_intensity"] = dict(annual_litres=round((ann("water") + (ann("recycled_water") if "recycled_water" in K else 0)) * 1000, 1), area_m2=area_m2)
    return out


# ---------------- BMS / IoT feeds ----------------
import hashlib, secrets, os

MAX_BATCH = 5000


def utcnow(): return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def new_key():
    k = "gbk_" + secrets.token_urlsafe(32); return k, k[:10], hash_key(k)


def hash_key(k): return hashlib.sha256(k.encode()).hexdigest()


def parse_ts(x):
    """Accepts ISO 8601 with Z or offset; returns UTC naive string 'YYYY-MM-DDTHH:MM:SS'."""
    try:
        t = dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except Exception: raise MeterError(f"invalid timestamp {x!r}; use ISO 8601, e.g. 2026-01-31T10:15:00Z")
    if t.tzinfo: t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    if t > utcnow() + dt.timedelta(days=1): raise MeterError("timestamp is in the future")
    return t.replace(microsecond=0).isoformat()


def median_prev(days, day, n=14):
    prev = [v for k, v in days.items() if day - dt.timedelta(days=n) <= k < day and v > 0]
    return (statistics.median(prev), len(prev)) if prev else (None, 0)
