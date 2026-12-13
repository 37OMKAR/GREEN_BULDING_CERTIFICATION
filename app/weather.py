"""Weather data (Open-Meteo archive, no key needed) and weather-normalised energy use.

Heating/cooling degree days are summed per month; monthly consumption is regressed on them (kWh = a + b*CDD + c*HDD) and the model is used to say
what a typical year would have used, so a hot summer does not look like an efficiency failure. Network access is isolated in `http_get` for tests."""
from __future__ import annotations
import datetime as dt, os, httpx

BASE = os.environ.get("WEATHER_BASE", "https://archive-api.open-meteo.com/v1/archive")
HDD_BASE, CDD_BASE = float(os.environ.get("HDD_BASE_C", "18")), float(os.environ.get("CDD_BASE_C", "24"))


class WeatherError(Exception): pass


def http_get(url, params):
    try:
        r = httpx.get(url, params=params, timeout=30.0); r.raise_for_status(); return r.json()
    except (httpx.HTTPError, ValueError) as e: raise WeatherError(f"could not reach the weather service: {type(e).__name__}")


def fetch_daily(lat, lon, start: dt.date, end: dt.date):
    """-> {date: mean temperature C}. The archive trails real time by about five days, so the end is clamped."""
    end = min(end, dt.date.today() - dt.timedelta(days=6))
    if end < start: return {}
    j = http_get(BASE, {"latitude": round(lat, 3), "longitude": round(lon, 3), "start_date": start.isoformat(), "end_date": end.isoformat(),
                        "daily": "temperature_2m_mean", "timezone": "UTC"})
    try: days, temps = j["daily"]["time"], j["daily"]["temperature_2m_mean"]
    except (KeyError, TypeError): raise WeatherError("unexpected answer from the weather service")
    return {dt.date.fromisoformat(d): t for d, t in zip(days, temps) if t is not None}


def monthly_degree_days(daily, hdd_base=HDD_BASE, cdd_base=CDD_BASE):
    """-> {'YYYY-MM': dict(hdd, cdd, days)}"""
    out = {}
    for day, t in sorted(daily.items()):
        k = f"{day.year}-{day.month:02d}"; m = out.setdefault(k, dict(hdd=0.0, cdd=0.0, days=0))
        m["hdd"] += max(0.0, hdd_base - t); m["cdd"] += max(0.0, t - cdd_base); m["days"] += 1
    return {k: dict(hdd=round(v["hdd"], 1), cdd=round(v["cdd"], 1), days=v["days"]) for k, v in out.items()}


def _solve(a, b):
    n = len(b); m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        if abs(m[p][i]) < 1e-9: return None
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                f = m[r][i] / m[i][i]; m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def fit(y, cols):
    """Ordinary least squares with intercept. cols: list of explanatory series. Returns (coefs, r2) or None when degenerate."""
    n = len(y); k = len(cols) + 1
    if n < k + 2: return None
    X = [[1.0] + [c[i] for c in cols] for i in range(n)]
    xtx = [[sum(X[r][i] * X[r][j] for r in range(n)) for j in range(k)] for i in range(k)]
    xty = [sum(X[r][i] * y[r] for r in range(n)) for i in range(k)]
    beta = _solve(xtx, xty)
    if beta is None: return None
    pred = [sum(b * x for b, x in zip(beta, row)) for row in X]; mean = sum(y) / n
    ss_tot = sum((v - mean) ** 2 for v in y); ss_res = sum((v - p) ** 2 for v, p in zip(y, pred))
    return beta, (1 - ss_res / ss_tot) if ss_tot > 0 else 0.0


def normalise(series, dd_actual, dd_typical_annual):
    """series: [{'month','value'}] of complete months; dd_actual: monthly degree days; dd_typical_annual: {'hdd','cdd'} for a normal year.
    Returns the fitted model and the consumption a typical year would have needed. Only terms that improve the fit are kept."""
    rows = [(x["value"], dd_actual[x["month"]]) for x in series if x["month"] in dd_actual and x["value"] > 0 and dd_actual[x["month"]]["days"] >= 27]
    if len(rows) < 8: return dict(ok=False, reason=f"need at least 8 complete months with weather data (have {len(rows)})")
    y = [r[0] for r in rows]; hdd = [r[1]["hdd"] for r in rows]; cdd = [r[1]["cdd"] for r in rows]
    best = None
    for name, cols in (("cdd", [cdd]), ("hdd", [hdd]), ("cdd+hdd", [cdd, hdd])):
        f = fit(y, cols)
        if f is None: continue
        beta, r2 = f
        if any(b < 0 for b in beta[1:]): continue            # a negative weather effect is not physical for a load
        if best is None or r2 > best[2] + 0.03: best = (name, beta, r2)   # prefer the simpler model unless clearly better
    if best is None:
        return dict(ok=False, reason="consumption does not respond to temperature in a usable way; weather normalisation was not applied")
    name, beta, r2 = best; a = beta[0]; terms = name.split("+")
    typical = a * 12 + sum(b * dd_typical_annual[t] for b, t in zip(beta[1:], terms))
    actual_dd = {t: sum(v[t] for v in dd_actual.values()) for t in ("hdd", "cdd")}
    window = a * 12 + sum(b * sum(r[1][t] for r in rows) / len(rows) * 12 for b, t in zip(beta[1:], terms))
    return dict(ok=True, model=name, intercept=round(a, 2), slopes={t: round(b, 4) for b, t in zip(beta[1:], terms)}, r2=round(r2, 3),
                months_used=len(rows), baseload_share=round(a * 12 / typical, 3) if typical > 0 else None, typical_year=round(typical, 1),
                weather_explains="strongly" if r2 >= 0.7 else "moderately" if r2 >= 0.4 else "weakly", window_modelled_year=round(window, 1))
