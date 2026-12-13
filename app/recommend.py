"""Recommendations: (1) credits that could still add points, ranked, (2) catalogue measures matched to weak indicators with simple payback.
Nothing here is shipped as data: measures come from the admin-managed catalogue, each with a named source."""
INDICATORS = {"eui": ("kWh/m²/yr", "energy"), "water_intensity": ("kL/m²/yr", "water"), "operational_carbon": ("kgCO2e/m²/yr", "carbon"), "waste_diversion": ("%", "waste")}


class MeasureError(ValueError): pass


def validate_measure(d):
    if not (d.get("name") or "").strip(): raise MeasureError("a measure name is required")
    if d.get("indicator") not in INDICATORS: raise MeasureError(f"indicator must be one of {list(INDICATORS)}")
    sp = d.get("saving_pct")
    if isinstance(sp, bool) or not isinstance(sp, (int, float)) or not 0 < sp <= 100: raise MeasureError("saving_pct must be above 0 and at most 100")
    cx = d.get("capex_per_m2")
    if cx is not None and (isinstance(cx, bool) or not isinstance(cx, (int, float)) or cx < 0): raise MeasureError("capex_per_m2 must be 0 or more")
    if not (d.get("source") or "").strip(): raise MeasureError("a source is required: savings figures must be traceable")


def credit_gaps(rows, limit=8):
    """rows: report credit rows. Ranked by points still available, easiest first (evidence already accepted)."""
    out = []
    for r in rows:
        if r.get("mandatory") or r.get("decision") == "Not applicable": continue
        left = (r["max"] or 0) - (r["claimed"] or 0)
        if left <= 0: continue
        ready = r.get("evidence_state") == "accepted"
        out.append({"credit": r["code"], "name": r["name"], "category": r["category"], "points_available": left, "claimed": r["claimed"], "max": r["max"],
                    "evidence_state": r.get("evidence_state"), "effort": "low" if ready else "medium" if r.get("evidence_state") in ("pending", "rejected", "expired") else "high"})
    rank = {"low": 0, "medium": 1, "high": 2}
    out.sort(key=lambda x: (rank[x["effort"]], -x["points_available"], x["credit"])); return out[:limit]


def measures_for(measures, building, latest, rate=None):
    """latest: {indicator: (value, unit, basis)}; rate: money per kWh (optional). Returns recommendations sorted by payback / saving."""
    area = building.built_up_area or 0; recs = []
    for m in measures:
        if not m.active or (m.applies_categories and building.category not in m.applies_categories): continue
        cur = latest.get(m.indicator)
        if not cur or cur[0] is None: continue
        value, unit, basis = cur; unit_i, domain = INDICATORS[m.indicator]
        if m.indicator == "waste_diversion": saving = round((100 - value) * m.saving_pct / 100, 1); sv = f"+{saving} points of diversion"
        else: saving = round(value * m.saving_pct / 100, 2); sv = f"-{saving} {unit_i}"
        capex = round(m.capex_per_m2 * area, 0) if m.capex_per_m2 is not None and area else None
        annual_money = round(saving * area * rate, 0) if m.indicator == "eui" and rate and area else None
        payback = round(capex / annual_money, 1) if capex and annual_money else None
        recs.append({"measure_id": m.id, "name": m.name, "domain": domain, "indicator": m.indicator, "current": round(value, 2), "unit": unit_i, "current_basis": basis, "expected_change": sv,
                     "saving_pct_of_indicator": m.saving_pct, "capex_estimate": capex, "annual_saving_money": annual_money, "simple_payback_years": payback, "source": m.source,
                     "note": "Estimate: catalogue saving applied to the latest recorded value; confirm with an energy/water audit before committing."})
    recs.sort(key=lambda r: (r["simple_payback_years"] is None, r["simple_payback_years"] or 0, -r["saving_pct_of_indicator"])); return recs
