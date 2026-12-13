"""Net-zero evaluation across energy, water, waste and operational carbon. Criteria are explicit and returned with the result."""

CRITERIA = {
    "energy": "On-site renewable generation / grid-supplied energy (electricity and gas meters) over 12 months. Achieved at 100% or more; near at 75%.",
    "water": "Alternative water (harvested rainwater + recycled water) / total water supply over the recorded months. Achieved at 100%; near at 75%.",
    "waste": "Waste diversion from the register (reused + recycled + recovered) / total, operation phase. Achieved at 90% or more (zero waste to landfill); near at 75%.",
    "carbon": "Operational carbon after offsets. Achieved when net <= 0 and offsets are at most 20% of gross; 'achieved with offsets' when net <= 0 but offsets exceed 20%; near when net <= 25% of gross.",
}
LEVELS = {"energy": (100, 75), "water": (100, 75), "waste": (90, 75)}


def _pct_status(dim, pct):
    ach, near = LEVELS[dim]
    return "achieved" if pct >= ach else "near" if pct >= near else "not_met"


def energy(gen_kwh, grid_kwh, source):
    if gen_kwh is None or grid_kwh is None: return {"status": "no_data", "detail": "No 12-month meter data (electricity plus solar) and no manual figures given."}
    pct = 100.0 if grid_kwh <= 0 and gen_kwh >= 0 else 100 * gen_kwh / grid_kwh
    r = {"status": _pct_status("energy", pct), "value": round(pct, 1), "unit": "% of grid energy offset", "generation_kwh": round(gen_kwh, 1), "grid_kwh": round(grid_kwh, 1), "source": source}
    if r["status"] != "achieved": r["gap"] = f"{max(0, grid_kwh - gen_kwh):,.0f} kWh more on-site renewable generation (or savings) per year"
    return r


def water(alt_kl, supply_kl, source):
    if alt_kl is None or not supply_kl: return {"status": "no_data", "detail": "No water balance data and no manual figures given."}
    pct = 100 * alt_kl / supply_kl
    r = {"status": _pct_status("water", pct), "value": round(pct, 1), "unit": "% from alternative sources", "alternative_kl": round(alt_kl, 1), "supply_kl": round(supply_kl, 1), "source": source}
    if r["status"] != "achieved": r["gap"] = f"{max(0, supply_kl - alt_kl):,.0f} kL of freshwater still drawn in the recorded period"
    return r


def waste(pct, total_kg, source):
    if pct is None: return {"status": "no_data", "detail": "No operation-phase waste recorded in the register and no manual figure given."}
    r = {"status": _pct_status("waste", pct), "value": round(pct, 1), "unit": "% diverted from landfill", "total_kg": total_kg, "source": source}
    if r["status"] != "achieved" and total_kg: r["gap"] = f"{max(0, 0.9 * total_kg - total_kg * pct / 100):,.0f} kg more waste to divert"
    return r


def carbon(gross, offsets, source):
    if gross is None: return {"status": "no_data", "detail": "No operational carbon calculation and no manual figure given."}
    offsets = offsets or 0.0; net = gross - offsets
    if net <= 0: st = "achieved" if offsets <= 0.2 * gross else "achieved_with_offsets"
    elif net <= 0.25 * gross: st = "near"
    else: st = "not_met"
    r = {"status": st, "value": round(net, 2), "unit": "tCO2e net after offsets", "gross_tco2e": round(gross, 2), "offsets_tco2e": round(offsets, 2), "source": source}
    if offsets > 0: r["offset_share_pct"] = round(100 * offsets / gross, 1) if gross else None
    if net > 0: r["gap"] = f"{net:,.1f} tCO2e per year still to cut or offset"
    return r


def overall(dims):
    st = {k: v["status"] for k, v in dims.items()}; missing = [k for k, v in st.items() if v == "no_data"]
    ok = [k for k, v in st.items() if v in ("achieved", "achieved_with_offsets")]
    if missing: o = "incomplete"
    elif len(ok) == len(st): o = "net_zero"
    else: o = "partial"
    return {"status": o, "achieved": ok, "missing": missing, "not_yet": [k for k, v in st.items() if v in ("near", "not_met")],
            "offset_reliant": st.get("carbon") == "achieved_with_offsets",
            "summary": {"incomplete": f"Cannot be concluded: no data for {', '.join(missing)}.", "net_zero": "All four dimensions are achieved." + (" Carbon relies on offsets." if st.get("carbon") == "achieved_with_offsets" else ""),
                        "partial": f"{len(ok)} of {len(st)} dimensions achieved."}[o]}


def evaluate(inp):
    """inp: {energy:(gen,grid,src), water:(alt,supply,src), waste:(pct,total_kg,src), carbon:(gross,offsets,src), embodied:{...}|None}"""
    dims = {"energy": energy(*inp["energy"]), "water": water(*inp["water"]), "waste": waste(*inp["waste"]), "carbon": carbon(*inp["carbon"])}
    return {"dimensions": dims, "overall": overall(dims), "criteria": CRITERIA, "embodied_carbon": inp.get("embodied")}
