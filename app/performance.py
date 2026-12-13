"""Energy and water performance helpers: baseline reduction, per-occupant use, base load and night-flow leak screening.

Everything here is arithmetic on data the platform already holds. Results are INDICATIVE screening values: they are not
weather-normalised, not an audit and not a certification result."""
import datetime as dt, statistics

BASELINE_KINDS = {"energy_eui": "kWh/m2/year", "water_intensity": "L/m2/year"}


class PerfError(Exception): pass


def reduction(baseline, current):
    """Percentage reduction against a baseline (positive = better). None when the baseline is not usable."""
    if baseline is None or baseline <= 0 or current is None: return None
    return round(100 * (baseline - current) / baseline, 1)


def per_occupant_litres_per_day(fresh_kl, months, occupants):
    """Litres per person per day from freshwater volume over `months` months. `occupants` is the design capacity unless told otherwise."""
    if not occupants or occupants <= 0 or not months or months <= 0 or fresh_kl is None: return None
    return round(fresh_kl * 1000 / (months * 365 / 12) / occupants, 1)


def base_load(monthly_kwh):
    """Lowest month as a share of the average month, from at least 6 months of electricity use: a high share means a large always-on load."""
    vals = [v for v in monthly_kwh if v is not None and v >= 0]
    if len(vals) < 6 or sum(vals) <= 0: return None
    avg = sum(vals) / len(vals)
    return {"lowest_month_kwh": round(min(vals), 1), "average_month_kwh": round(avg, 1), "lowest_share_pct": round(100 * min(vals) / avg, 1), "months": len(vals)}


def night_flow(samples, night_start=1, night_end=5, min_days=7, floor_pct=10.0, share_days=0.8):
    """Leak screening from interval samples (ts 'YYYY-MM-DDTHH:MM:SS' UTC, value = volume in the interval).

    For each day take the lowest interval inside the night window, expressed per hour using the sample spacing, and compare its median over the
    days with the average hourly rate. A floor that stays above `floor_pct` of the average on at least `share_days` of the days suggests continuous flow
    at night (possible leak or unmetered process). The window is in UTC; the building's local time is not known to the platform."""
    pts = []
    for ts, v in samples:
        try: pts.append((dt.datetime.fromisoformat(ts), float(v)))
        except (ValueError, TypeError): continue
    pts.sort()
    if len(pts) < 2: raise PerfError("not enough interval samples")
    gaps = sorted((b[0] - a[0]).total_seconds() for a, b in zip(pts, pts[1:]) if b[0] > a[0])
    step = statistics.median(gaps) if gaps else 0
    if step <= 0 or step > 3600: raise PerfError("interval samples must be at most hourly")
    per_h = 3600 / step; days = {}
    for t, v in pts: days.setdefault(t.date(), []).append((t, v))
    if len(days) < min_days: raise PerfError(f"need at least {min_days} days of samples, have {len(days)}")
    mins = []; avg_rates = []
    for d, rows in days.items():
        night = [v for t, v in rows if night_start <= t.hour < night_end]
        if not night: continue
        mins.append(min(night) * per_h); avg_rates.append(sum(v for _, v in rows) / len(rows) * per_h)
    if len(mins) < min_days: raise PerfError(f"need night-window samples on at least {min_days} days, have {len(mins)}")
    avg = statistics.mean(avg_rates); floor = statistics.median(mins)
    if avg <= 0: raise PerfError("average rate is zero")
    pct = 100 * floor / avg; over = sum(1 for m, a in zip(mins, avg_rates) if a > 0 and 100 * m / a >= floor_pct) / len(mins)
    return {"days": len(mins), "night_window_utc": f"{night_start:02d}:00-{night_end:02d}:00", "night_floor_per_hour": round(floor, 3), "average_per_hour": round(avg, 3), "night_floor_pct_of_average": round(pct, 1),
            "days_over_threshold_share": round(over, 2), "threshold_pct": floor_pct, "suspected_continuous_flow": over >= share_days and pct >= floor_pct,
            "note": "Indicative screening only; confirm with a site inspection. The night window is UTC."}
