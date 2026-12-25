"""Carbon targets, pathway and scenarios. Actuals come from recorded operational-carbon results whose period starts with a year."""
import re, datetime as dt


class PlanError(ValueError): pass


def year_of(period):
    m = re.match(r"\s*((?:19|20)\d{2})", period or ""); return int(m.group(1)) if m else None


def validate_target(d, this_year=None):
    this_year = this_year or dt.date.today().year
    by, ty = d.get("baseline_year"), d.get("target_year")
    for k, v in (("baseline_year", by), ("target_year", ty)):
        if isinstance(v, bool) or not isinstance(v, int) or not 1990 <= v <= 2100: raise PlanError(f"{k} must be a year between 1990 and 2100")
    if ty <= by: raise PlanError("target_year must be after baseline_year")
    p, a = d.get("target_pct_reduction"), d.get("target_tco2e")
    if (p is None) == (a is None): raise PlanError("give either target_pct_reduction or target_tco2e, not both")
    if p is not None and (isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 < p <= 100): raise PlanError("target_pct_reduction must be above 0 and at most 100")
    if a is not None and (isinstance(a, bool) or not isinstance(a, (int, float)) or a < 0): raise PlanError("target_tco2e must be 0 or more")
    b = d.get("baseline_tco2e")
    if b is not None and (isinstance(b, bool) or not isinstance(b, (int, float)) or b <= 0): raise PlanError("baseline_tco2e must be above 0")


def validate_scenario(d):
    if not (d.get("name") or "").strip(): raise PlanError("a scenario name is required")
    ms = d.get("measures")
    if not isinstance(ms, list) or not ms: raise PlanError("add at least one measure")
    for m in ms:
        if not isinstance(m, dict) or not (m.get("name") or "").strip(): raise PlanError("every measure needs a name")
        v = m.get("tco2e_per_year")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0: raise PlanError(f"{m.get('name')}: tco2e_per_year must be above 0")
        y = m.get("from_year")
        if isinstance(y, bool) or not isinstance(y, int) or not 1990 <= y <= 2100: raise PlanError(f"{m.get('name')}: from_year must be a year")


def actuals(rows):
    """rows: CalcResult-like (value tCO2e, period, id). Latest recorded value wins per year."""
    out = {}
    for r in sorted(rows, key=lambda r: r.id):
        y = year_of(r.period)
        if y and r.value is not None: out[y] = r.value
    return out


def pathway(t, act, scenario=None, horizon_end=None):
    by, ty = t.baseline_year, t.target_year
    base = t.baseline_tco2e if t.baseline_tco2e else act.get(by)
    if not base: return {"ready": False, "reason": f"no baseline: record operational carbon for {by} (period starting {by}) or enter baseline_tco2e"}
    target = t.target_tco2e if t.target_tco2e is not None else base * (1 - t.target_pct_reduction / 100)
    last_actual_year = max((y for y in act if y >= by), default=by); last = act.get(last_actual_year, base)
    rows = []
    for y in range(by, (horizon_end or ty) + 1):
        planned = base + (target - base) * min(1, (y - by) / (ty - by))
        row = {"year": y, "pathway": round(planned, 2), "actual": round(act[y], 2) if y in act else None}
        if scenario and y > last_actual_year:
            saved = sum(m["tco2e_per_year"] for m in scenario["measures"] if m["from_year"] <= y)
            row["scenario"] = round(max(0.0, last - saved), 2)
        rows.append(row)
    yoy = [{"year": y, "change_pct": round(100 * (act[y] - act[y - 1]) / act[y - 1], 1)} for y in sorted(act) if y - 1 in act and act[y - 1]]
    cur = next((r for r in reversed(rows) if r["actual"] is not None), None); status = None; gap = None
    if cur: gap = round(cur["actual"] - cur["pathway"], 2); status = "on track" if gap <= 0 else "behind pathway"
    hit = None
    if scenario:
        for r in rows:
            if r.get("scenario") is not None and r["scenario"] <= target: hit = r["year"]; break
    return {"ready": True, "baseline_tco2e": round(base, 2), "target_tco2e": round(target, 2), "baseline_year": by, "target_year": ty, "rows": rows, "year_on_year": yoy,
            "latest_actual_year": cur["year"] if cur else None, "gap_to_pathway_tco2e": gap, "status": status,
            "scenario_meets_target_in": hit, "scenario_meets_target_by_target_year": bool(hit and hit <= ty) if scenario else None,
            "note": "Actuals are operational (gross) emissions; offsets are not netted off. The pathway is a straight line from baseline to target."}
