"""Pure calculation functions. Each validates inputs and returns value, unit and method text."""
class CalcError(ValueError): pass

def _pos(**kw):
    for k, v in kw.items():
        if v is None or v < 0: raise CalcError(f"{k} must be >= 0")
def _den(**kw):
    for k, v in kw.items():
        if v is None or v <= 0: raise CalcError(f"{k} must be > 0")

def eui(annual_kwh, area_m2):
    _pos(annual_kwh=annual_kwh); _den(area_m2=area_m2)
    return annual_kwh / area_m2, "kWh/m2/year", "annual energy / relevant floor area"

def renewable_share(renewable_kwh, total_kwh):
    _pos(renewable_kwh=renewable_kwh); _den(total_kwh=total_kwh)
    if renewable_kwh > total_kwh: raise CalcError("renewable_kwh cannot exceed total_kwh")
    return 100 * renewable_kwh / total_kwh, "%", "renewable energy / total energy in boundary"

def water_intensity(annual_litres, area_m2):
    _pos(annual_litres=annual_litres); _den(area_m2=area_m2)
    return annual_litres / area_m2, "L/m2/year", "annual water consumption / relevant area"

def water_reuse(reused_litres, wastewater_litres):
    _pos(reused_litres=reused_litres); _den(wastewater_litres=wastewater_litres)
    if reused_litres > wastewater_litres: raise CalcError("reused cannot exceed wastewater generated")
    return 100 * reused_litres / wastewater_litres, "%", "reused treated water / total wastewater generated"

def waste_diversion(reused_kg, recycled_kg, recovered_kg, total_kg):
    _pos(reused_kg=reused_kg, recycled_kg=recycled_kg, recovered_kg=recovered_kg); _den(total_kg=total_kg)
    div = reused_kg + recycled_kg + recovered_kg
    if div > total_kg: raise CalcError("diverted waste cannot exceed total (landfill/disposal is NOT diverted)")
    return 100 * div / total_kg, "%", "(reused+recycled+recovered) / total waste generated"

def green_cover(green_m2, site_m2):
    _pos(green_m2=green_m2); _den(site_m2=site_m2)
    if green_m2 > site_m2: raise CalcError("green area cannot exceed site area")
    return 100 * green_m2 / site_m2, "%", "vegetated area / total site area"

def ghg(items):
    """items: [{activity, quantity, factor_kg_per_unit, scope}] -> gross by scope. Offsets are NOT netted here."""
    by = {}; total = 0.0
    for i in items:
        _pos(quantity=i["quantity"], factor=i["factor_kg_per_unit"])
        t = i["quantity"] * i["factor_kg_per_unit"] / 1000.0
        by[i["scope"]] = by.get(i["scope"], 0.0) + t; total += t
    return {"gross_tco2e": total, "by_scope": by}

def carbon_report(gross_tco2e, reductions_tco2e=0.0, offsets_tco2e=0.0):
    """Gross, reductions and offsets are reported SEPARATELY; offsets never silently deducted."""
    _pos(gross=gross_tco2e, reductions=reductions_tco2e, offsets=offsets_tco2e)
    return {"gross_tco2e": gross_tco2e, "reductions_tco2e": reductions_tco2e, "offsets_tco2e": offsets_tco2e,
            "net_after_offsets_tco2e": gross_tco2e - offsets_tco2e,
            "note": "offsets reported as a separate category; gross is the headline figure"}

def embodied_carbon(materials):
    """materials: [{name, quantity, factor_kg_per_unit, stage}] -> tCO2e per life-cycle stage (A1-A3, A4, A5 ...)."""
    stages = {}
    for m in materials:
        _pos(quantity=m["quantity"], factor=m["factor_kg_per_unit"])
        stages[m.get("stage", "A1-A3")] = stages.get(m.get("stage", "A1-A3"), 0.0) + m["quantity"] * m["factor_kg_per_unit"] / 1000.0
    return {"by_stage_tco2e": stages, "total_tco2e": sum(stages.values())}

def energy_savings(baseline_kwh, actual_kwh, drivers=None):
    """Baseline normalised to reporting-year conditions, then compared with actual.
    drivers: [{name, baseline, reporting, weight}] where weight = share (0..1) of baseline energy that scales with the driver.
    adjusted = baseline * (1 + sum(weight * (reporting/baseline - 1))). Sum of weights must be <= 1. Fixed load = 1 - sum(weights)."""
    _pos(baseline_kwh=baseline_kwh, actual_kwh=actual_kwh); _den(baseline_kwh=baseline_kwh)
    drivers = drivers or []; wsum = 0.0; factor = 1.0; detail = []
    for d in drivers:
        _den(driver_baseline=d["baseline"], driver_reporting=d["reporting"])
        if not 0 <= d["weight"] <= 1: raise CalcError("driver weight must be between 0 and 1")
        wsum += d["weight"]; ratio = d["reporting"] / d["baseline"]
        factor += d["weight"] * (ratio - 1); detail.append({"name": d["name"], "ratio": round(ratio, 4), "weight": d["weight"]})
    if wsum > 1.0 + 1e-9: raise CalcError("driver weights must sum to <= 1")
    adjusted = baseline_kwh * factor
    saving = adjusted - actual_kwh
    return {"baseline_kwh": baseline_kwh, "adjusted_baseline_kwh": adjusted, "actual_kwh": actual_kwh,
            "savings_kwh": saving, "savings_pct": 100 * saving / adjusted if adjusted else 0.0,
            "fixed_load_share": 1 - wsum, "drivers": detail,
            "status": "estimated (modelled adjustment), not metered savings"}


def rainwater_potential(catchment_m2, rainfall_mm, runoff_coefficient=0.8, collection_efficiency=0.9):
    _pos(catchment_m2=catchment_m2, rainfall_mm=rainfall_mm)
    if not (0 < runoff_coefficient <= 1 and 0 < collection_efficiency <= 1): raise CalcError("runoff_coefficient and collection_efficiency must be in (0, 1]")
    kl = catchment_m2 * rainfall_mm / 1000 * runoff_coefficient * collection_efficiency
    return kl, "kL/year", "catchment area x rainfall x runoff coefficient x collection efficiency"


def ventilation_rate(people, floor_area_m2, design_airflow_ls, rate_per_person_ls=2.5, rate_per_m2_ls=0.3):
    """Breathing-zone outdoor airflow, Vbz = Rp x people + Ra x area (the structure used in ASHRAE 62.1). The default rates are office values:
    pass the rates your standard requires. Result = design airflow as a % of the required airflow (100 or more passes)."""
    _pos(people=people, floor_area_m2=floor_area_m2, design_airflow_ls=design_airflow_ls, rate_per_person_ls=rate_per_person_ls, rate_per_m2_ls=rate_per_m2_ls)
    req = rate_per_person_ls * people + rate_per_m2_ls * floor_area_m2
    if req <= 0: raise CalcError("required airflow works out as zero: give people or floor area")
    return 100 * design_airflow_ls / req, "% of required", f"design outdoor air / (Rp {rate_per_person_ls:g} L/s per person x {people:g} people + Ra {rate_per_m2_ls:g} L/s per m2 x {floor_area_m2:g} m2) = {req:.1f} L/s"


def daylight_factor(window_area_m2, room_surface_area_m2, glazing_transmittance=0.7, sky_angle_deg=65.0, mean_reflectance=0.5):
    """Average daylight factor (BRE method): DF = Tw x Aw x theta / (A x (1 - R^2)), in %. A simplified screening check,
    not a simulation; it does not model glare, shading, orientation or obstruction detail beyond the vertical sky angle."""
    _pos(window_area_m2=window_area_m2); _den(room_surface_area_m2=room_surface_area_m2)
    if not 0 < glazing_transmittance <= 1: raise CalcError("glazing_transmittance must be in (0, 1]")
    if not 0 < sky_angle_deg <= 90: raise CalcError("sky_angle_deg must be in (0, 90]")
    if not 0 <= mean_reflectance < 1: raise CalcError("mean_reflectance must be in [0, 1)")
    return glazing_transmittance * window_area_m2 * sky_angle_deg / (room_surface_area_m2 * (1 - mean_reflectance ** 2)), "% daylight factor", "BRE average daylight factor: Tw x Aw x theta / (A x (1 - R^2))"
