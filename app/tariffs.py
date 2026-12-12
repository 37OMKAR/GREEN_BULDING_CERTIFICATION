"""Utility tariffs (flat or slab) and cost calculation."""
import datetime as dt, re
from .metering import KINDS, MeterError

BILLABLE = [k for k in KINDS if k != "solar"]
DAYSETS = {"all": set(range(7)), "weekdays": set(range(5)), "weekends": {5, 6}}


def _hour_in(sh, eh, h): return sh <= h < eh if sh < eh else (h >= sh or h < eh)


def check_tariff(kind, slabs, fixed, effective_from, effective_to, currency, tou_periods=None, demand_rate=None, demand_interval=None, utc_offset=0):
    if kind not in BILLABLE: raise MeterError(f"kind must be one of {sorted(BILLABLE)}")
    if not re.fullmatch(r"[A-Z]{3}", currency or ""): raise MeterError("currency must be a 3-letter code such as INR")
    if fixed is None or fixed < 0: raise MeterError("fixed_monthly must be zero or more")
    try:
        f = dt.date.fromisoformat(effective_from); t = dt.date.fromisoformat(effective_to) if effective_to else None
    except Exception: raise MeterError("effective dates must be YYYY-MM-DD")
    if t and t < f: raise MeterError("effective_to is before effective_from")
    if not slabs: raise MeterError("at least one slab is required")
    last = 0
    for n, s in enumerate(slabs):
        if s.get("rate") is None or s["rate"] < 0: raise MeterError("each slab needs a rate of zero or more")
        up = s.get("up_to")
        if n < len(slabs) - 1:
            if up is None or up <= last: raise MeterError("slab limits must increase, and only the last slab may be open-ended")
            last = up
        elif up is not None: raise MeterError("the last slab must be open-ended (up_to null)")
    if tou_periods or demand_rate is not None:
        if kind != "electricity": raise MeterError("time-of-use and demand charges apply to electricity tariffs only")
    if not -720 <= (utc_offset or 0) <= 840: raise MeterError("utc_offset_minutes must be between -720 and 840")
    if demand_rate is not None:
        if demand_rate < 0: raise MeterError("demand_rate must be zero or more")
        if demand_interval not in (15, 30, 60): raise MeterError("demand_interval_minutes must be 15, 30 or 60")
    if tou_periods:
        if len(slabs) != 1: raise MeterError("a time-of-use tariff uses one open-ended slab as the rate for hours no period covers")
        seen = {}; names = set()
        for p in tou_periods:
            n = (p.get("name") or "").strip()
            if not n or n in names: raise MeterError("each period needs a unique name")
            names.add(n)
            if p.get("rate") is None or p["rate"] < 0: raise MeterError(f"period {n}: rate must be zero or more")
            sh, eh = p.get("start_hour"), p.get("end_hour")
            if not (isinstance(sh, int) and isinstance(eh, int) and 0 <= sh <= 23 and 1 <= eh <= 24 and sh != eh): raise MeterError(f"period {n}: start_hour 0-23 and end_hour 1-24, not equal (a window like 22 to 6 wraps past midnight)")
            if p.get("days", "all") not in DAYSETS: raise MeterError(f"period {n}: days must be all, weekdays or weekends")
            for wd in range(7):
                if wd not in DAYSETS[p.get("days", "all")]: continue
                for h in range(24):
                    if _hour_in(sh, eh, h):
                        if (wd, h) in seen: raise MeterError(f"period {n} overlaps period {seen[(wd, h)]}")
                        seen[(wd, h)] = n
        tou_periods = [dict(name=p["name"].strip(), start_hour=p["start_hour"], end_hour=p["end_hour"], days=p.get("days", "all"), rate=float(p["rate"])) for p in tou_periods]
    return [dict(up_to=s.get("up_to"), rate=float(s["rate"])) for s in slabs]


def month_cost(tariff, units):
    """Cost for one month's consumption: fixed charge + units charged slab by slab."""
    cost = tariff.fixed_monthly or 0; left = max(units, 0); prev = 0
    for s in tariff.slabs:
        width = (s["up_to"] - prev) if s["up_to"] is not None else left
        use = min(left, width); cost += use * s["rate"]; left -= use; prev = s["up_to"] if s["up_to"] is not None else prev
        if left <= 0: break
    return round(cost, 2)


def in_effect(tariffs, kind, day):
    iso = day.isoformat()
    for t in tariffs:
        if t.active and t.kind == kind and t.effective_from <= iso and (not t.effective_to or iso <= t.effective_to): return t
    return None


def overlap(tariffs, kind, f, t):
    f = f; t = t or "9999-12-31"
    for x in tariffs:
        if x.active and x.kind == kind and x.effective_from <= t and (x.effective_to or "9999-12-31") >= f: return x
    return None


def bill_alloc(bills, first, last):
    """Spread each bill's amount evenly over its days; return amount falling in [first,last]."""
    tot = 0.0
    for b in bills:
        s, e = dt.date.fromisoformat(b.period_start), dt.date.fromisoformat(b.period_end); per = b.amount / ((e - s).days + 1)
        lo, hi = max(s, first), min(e, last)
        if hi >= lo: tot += per * ((hi - lo).days + 1)
    return round(tot, 2)


def uses_interval(t): return bool(t and (t.tou_periods or t.demand_rate is not None))


def _local(ts, offset): return dt.datetime.fromisoformat(ts) + dt.timedelta(minutes=offset or 0)


def compute(t, samples, interval, first, last):
    """Interval-based monthly cost. samples: [(ts_utc_iso, kWh used in the interval ending at ts)] summed across meters.
    Energy is priced by the period of the interval's START (local time); demand is the highest average kW over fixed blocks of
    demand_interval_minutes. Returns None when there is too little data to price the month."""
    days = (last - first).days + 1; expected = days * 1440 / interval; per = {}; blocks = {}; n = 0; total_kwh = 0.0
    base = t.slabs[-1]["rate"]; dim = t.demand_interval_minutes or 30
    for ts, kwh in samples:
        start = _local(ts, t.utc_offset_minutes) - dt.timedelta(minutes=interval)
        if not (first <= start.date() <= last): continue
        n += 1; total_kwh += kwh; name, rate = "standard", base
        for p in (t.tou_periods or []):
            if start.weekday() in DAYSETS[p.get("days", "all")] and _hour_in(p["start_hour"], p["end_hour"], start.hour): name, rate = p["name"], p["rate"]; break
        e = per.setdefault(name, dict(kwh=0.0, cost=0.0)); e["kwh"] += kwh; e["cost"] += kwh * rate
        if t.demand_rate is not None:
            key = (start.date(), (start.hour * 60 + start.minute) // dim); blocks[key] = blocks.get(key, 0) + kwh
    if not n or n / expected < 0.9: return None
    peak_kw = None; peak_at = None
    if blocks:
        span = max(dim, interval) / 60
        k, v = max(blocks.items(), key=lambda x: x[1]); peak_kw = round(v / span, 2); peak_at = f"{k[0]} {k[1] * dim // 60:02d}:{k[1] * dim % 60:02d} local"
    energy = round(sum(x["cost"] for x in per.values()), 2); demand = round(peak_kw * t.demand_rate, 2) if peak_kw is not None and t.demand_rate is not None else 0.0
    fixed = t.fixed_monthly or 0
    return dict(energy=energy, demand=demand, fixed=fixed, total=round(energy + demand + fixed, 2), peak_kw=peak_kw, peak_at=peak_at, kwh=round(total_kwh, 2),
                by_period={k: dict(kwh=round(v["kwh"], 2), cost=round(v["cost"], 2)) for k, v in per.items()}, coverage=round(n / expected, 3))
