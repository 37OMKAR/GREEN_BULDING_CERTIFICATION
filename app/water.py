"""Water balance: monthly sources, uses and the wastewater chain, with consistency checks and indicators."""
from .calculators import water_intensity, water_reuse, CalcError

SOURCES = {"municipal": "Municipal supply", "groundwater": "Groundwater / borewell", "tanker": "Tanker", "rainwater": "Harvested rainwater",
           "recycled_onsite": "Recycled (treated) water used on site", "other_source": "Other source"}
USES = {"flushing": "Flushing", "domestic": "Domestic (drinking, washing)", "cooling": "Cooling towers / HVAC make-up", "irrigation": "Landscape irrigation",
        "process": "Process / cleaning", "other_use": "Other use"}
WASTE_CHAIN = {"wastewater_generated": "Wastewater generated", "wastewater_treated": "Wastewater treated in STP",
               "treated_reused": "Treated water reused", "treated_discharged": "Treated water discharged"}
KINDS = {**SOURCES, **USES, **WASTE_CHAIN}
FRESH = ("municipal", "groundwater", "tanker", "other_source")
ALT = ("rainwater", "recycled_onsite")
TOL = 0.10        # unaccounted water above 10 % of supply is flagged (leaks, missing meters)


def _sum(m, keys): return sum(m.get(k, 0) or 0 for k in keys)


def month_row(month, m):
    supply = _sum(m, SOURCES); demand = _sum(m, USES); un = supply - demand; flags = []
    if supply > 0 or demand > 0:
        base = max(supply, demand) or 1
        if abs(un) > TOL * base: flags.append(f"{month}: supply and use differ by {abs(un):.1f} kL ({100 * abs(un) / base:.0f}%); {'possible leaks or unmetered supply' if un > 0 else 'use exceeds recorded supply; a source is missing'}")
    g, t, r, d = (m.get(k) for k in ("wastewater_generated", "wastewater_treated", "treated_reused", "treated_discharged"))
    if g is not None and t is not None and t > g + 1e-9: flags.append(f"{month}: treated wastewater exceeds wastewater generated")
    if t is not None and r is not None and r > t + 1e-9: flags.append(f"{month}: reused treated water exceeds treated water")
    if t is not None and r is not None and d is not None and abs((t - r) - d) > max(0.05 * t, 0.5): flags.append(f"{month}: treated - reused ({t - r:.1f} kL) does not match discharged ({d:.1f} kL)")
    ru = m.get("recycled_onsite")
    if r is not None and ru is not None and ru > r + 1e-9: flags.append(f"{month}: recycled water used on site exceeds treated water reused")
    return {"month": month, "supply_kl": round(supply, 2), "use_kl": round(demand, 2), "unaccounted_kl": round(un, 2), "flags": flags,
            "fresh_kl": round(_sum(m, FRESH), 2), "alternative_kl": round(_sum(m, ALT), 2), "values": {k: v for k, v in m.items()}}


def balance(area_m2, by_month):
    """by_month: {'YYYY-MM': {kind: kl}}"""
    rows = [month_row(k, by_month[k]) for k in sorted(by_month)]
    n = len(rows); flags = [f for r in rows for f in r["flags"]]
    tot = {k: round(sum((by_month[r["month"]].get(k) or 0) for r in rows), 2) for k in KINDS}
    supply = sum(r["supply_kl"] for r in rows); fresh = sum(r["fresh_kl"] for r in rows); alt = sum(r["alternative_kl"] for r in rows)
    out = {"months": rows, "months_covered": n, "totals": tot, "supply_kl": round(supply, 2), "use_kl": round(sum(r["use_kl"] for r in rows), 2),
           "fresh_kl": round(fresh, 2), "alternative_kl": round(alt, 2), "flags": flags, "indicators": {}, "notes": []}
    if supply > 0: out["indicators"]["alternative_source_share_pct"] = round(100 * alt / supply, 1)
    if n and area_m2:
        f = 12 / n; out["annualisation_factor"] = round(f, 3)
        if n < 12: out["notes"].append(f"Only {n} month(s) recorded; annual figures are scaled by {f:.2f} and should be treated as estimates.")
        if fresh > 0:
            v, u, _ = water_intensity(fresh * 1000 * f, area_m2); out["indicators"]["freshwater_intensity"] = {"value": round(v, 1), "unit": u}
        g = tot["wastewater_generated"]
        if g > 0:
            try: v, u, _ = water_reuse(min(tot["treated_reused"], g) * 1000, g * 1000); out["indicators"]["wastewater_reuse"] = {"value": round(v, 1), "unit": u}
            except CalcError: pass
    elif n: out["notes"].append("Building has no built-up area recorded; intensity cannot be calculated.")
    return out
