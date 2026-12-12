"""Utility tariffs (flat or slab) and cost calculation."""
import datetime as dt, re
from .metering import KINDS, MeterError

BILLABLE = [k for k in KINDS if k != "solar"]


def check_tariff(kind, slabs, fixed, effective_from, effective_to, currency):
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
