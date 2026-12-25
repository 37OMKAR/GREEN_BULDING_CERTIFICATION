"""Climate data connectors (Open-Meteo archive, NASA POWER) and derived climate indicators.

Data is fetched on demand for a building's rounded coordinates, stored with its provenance (provider, request, response hash, time) and summarised as
monthly climatology, annual series and a simple linear trend. Nothing here assigns a hazard level: levels are a judgement a person records in the
climate profile. Network access is isolated in `http_get` so tests can substitute a fake service. The response parsers follow the providers' published
formats; they have NOT been verified against the live services from this build environment (outbound access to them is not available here)."""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import httpx
from .config import env

PROVIDERS = {
    "open_meteo": {"name": "Open-Meteo historical weather API", "url": env("OPEN_METEO_BASE", "https://archive-api.open-meteo.com/v1/archive"), "licence": "CC BY 4.0 (check current terms at https://open-meteo.com/en/terms)",
                   "source_page": "https://open-meteo.com/en/docs/historical-weather-api"},
    "nasa_power": {"name": "NASA POWER monthly point API", "url": env("NASA_POWER_BASE", "https://power.larc.nasa.gov/api/temporal/monthly/point"), "licence": "NASA open data (check current terms at https://power.larc.nasa.gov/docs/)",
                   "source_page": "https://power.larc.nasa.gov/docs/services/api/"},
}
MIN_YEARS, MAX_YEARS = 5, 30


class ClimateError(Exception): pass


def http_get(url, params):
    try:
        r = httpx.get(url, params=params, timeout=60.0); r.raise_for_status(); return r.json()
    except (httpx.HTTPError, ValueError) as e: raise ClimateError(f"could not reach the climate service: {type(e).__name__}")


def _monthly_from_daily(times, temps, precs):
    acc = {}
    for d, t, p in zip(times, temps, precs):
        k = d[:7]; a = acc.setdefault(k, {"t": [], "p": 0.0, "pn": 0})
        if t is not None: a["t"].append(t)
        if p is not None: a["p"] += p; a["pn"] += 1
    return {k: {"temp_c": round(sum(v["t"]) / len(v["t"]), 2) if v["t"] else None, "precip_mm": round(v["p"], 1) if v["pn"] else None} for k, v in sorted(acc.items())}


def fetch_open_meteo(lat, lon, y0, y1, get=http_get):
    j = get(PROVIDERS["open_meteo"]["url"], {"latitude": round(lat, 3), "longitude": round(lon, 3), "start_date": f"{y0}-01-01", "end_date": f"{y1}-12-31",
                                             "daily": "temperature_2m_mean,precipitation_sum", "timezone": "UTC"})
    try: d = j["daily"]; return _monthly_from_daily(d["time"], d["temperature_2m_mean"], d["precipitation_sum"]), j
    except (KeyError, TypeError): raise ClimateError("unexpected answer from Open-Meteo")


def fetch_nasa_power(lat, lon, y0, y1, get=http_get):
    j = get(PROVIDERS["nasa_power"]["url"], {"parameters": "T2M,PRECTOTCORR", "community": "RE", "latitude": round(lat, 3), "longitude": round(lon, 3), "start": y0, "end": y1, "format": "JSON"})
    try: par = j["properties"]["parameter"]; t, p = par["T2M"], par["PRECTOTCORR"]
    except (KeyError, TypeError): raise ClimateError("unexpected answer from NASA POWER")
    out = {}
    for k, v in t.items():
        if len(k) != 6 or not k.isdigit() or not 1 <= int(k[4:]) <= 12: continue   # YYYY13 is the annual value
        ym = f"{k[:4]}-{k[4:]}"; days = (dt.date(int(k[:4]) + (int(k[4:]) == 12), int(k[4:]) % 12 + 1, 1) - dt.date(int(k[:4]), int(k[4:]), 1)).days
        pr = p.get(k); out[ym] = {"temp_c": None if v is None or v <= -990 else round(v, 2), "precip_mm": None if pr is None or pr <= -990 else round(pr * days, 1)}   # PRECTOTCORR is mm/day
    return dict(sorted(out.items())), j


FETCH = {"open_meteo": fetch_open_meteo, "nasa_power": fetch_nasa_power}


def summarise(monthly, min_months=9):
    """Climatology (mean per calendar month), annual series for complete-enough years, and a linear trend of annual mean temperature (per decade)."""
    cal = {m: {"t": [], "p": []} for m in range(1, 13)}; yrs = {}
    for k, v in monthly.items():
        y, m = int(k[:4]), int(k[5:])
        if v["temp_c"] is not None: cal[m]["t"].append(v["temp_c"])
        if v["precip_mm"] is not None: cal[m]["p"].append(v["precip_mm"])
        a = yrs.setdefault(y, {"t": [], "p": [], "n": 0}); a["n"] += 1
        if v["temp_c"] is not None: a["t"].append(v["temp_c"])
        if v["precip_mm"] is not None: a["p"].append(v["precip_mm"])
    clim = {f"{m:02d}": {"temp_c": round(sum(c["t"]) / len(c["t"]), 2) if c["t"] else None, "precip_mm": round(sum(c["p"]) / len(c["p"]), 1) if c["p"] else None, "years": len(c["t"])} for m, c in cal.items()}
    annual = {y: {"temp_c": round(sum(a["t"]) / len(a["t"]), 2), "precip_mm": round(sum(a["p"]), 1) if len(a["p"]) == 12 else None, "months": a["n"]} for y, a in sorted(yrs.items()) if len(a["t"]) >= min_months}
    out = {"climatology": clim, "annual": annual, "trend": None}
    ys = sorted(annual)
    if len(ys) >= MIN_YEARS:
        xs = [float(y) for y in ys]; ts = [annual[y]["temp_c"] for y in ys]; mx, mt = sum(xs) / len(xs), sum(ts) / len(ts)
        sxx = sum((x - mx) ** 2 for x in xs); slope = sum((x - mx) * (t - mt) for x, t in zip(xs, ts)) / sxx if sxx else 0.0
        out["trend"] = {"temp_c_per_decade": round(slope * 10, 2), "years": len(ys), "from": ys[0], "to": ys[-1], "note": "Ordinary least squares on annual mean temperature; a short record is noisy and this is not a climate-model projection."}
    valid = [c["temp_c"] for c in clim.values() if c["temp_c"] is not None]
    if valid: out["hottest_month_mean_c"] = max(valid); out["coldest_month_mean_c"] = min(valid)
    pm = [c["precip_mm"] for c in clim.values() if c["precip_mm"] is not None]
    if len(pm) == 12: out["annual_precip_mm"] = round(sum(pm), 1); out["driest_month_mm"] = min(pm); out["wettest_month_mm"] = max(pm)
    return out


def digest(obj): return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()
