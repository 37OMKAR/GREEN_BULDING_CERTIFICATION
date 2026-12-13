"""Construction monitoring: stage checklists (LIF-003), milestones with progress, scheduled inspections."""
import datetime as dt

PHASES = ("pre_design", "design", "construction", "commissioning", "handover")
# template checklists per lifecycle stage: (code, text, required)
TEMPLATES = {
    "pre_design": [
        ("PD-1", "Site boundary and area confirmed", True), ("PD-2", "Climate zone and hazard profile reviewed", True),
        ("PD-3", "Target certification level agreed with the client", True), ("PD-4", "Project team and responsibilities assigned", False),
        ("PD-5", "Feasibility energy and water targets set", False)],
    "design": [
        ("DS-1", "Energy model or baseline calculation completed", True), ("DS-2", "Water balance and rainwater plan prepared", True),
        ("DS-3", "Materials list with embodied-carbon estimate", False), ("DS-4", "Daylight and ventilation design reviewed", False),
        ("DS-5", "Framework version chosen and credits mapped to evidence", True)],
    "construction": [
        ("CN-1", "Construction waste management plan in force", True), ("CN-2", "Material delivery records and EPDs collected", True),
        ("CN-3", "Site inspections held on schedule", True), ("CN-4", "Open non-conformances closed or planned", True),
        ("CN-5", "Commissioning plan prepared", False)],
    "operation": [
        ("OP-1", "Meters installed and reading", True), ("OP-2", "Commissioning reports filed", True),
        ("OP-3", "Operations and maintenance manual handed over", False), ("OP-4", "Occupant guide issued", False),
        ("OP-5", "Monthly operations reports running", False)],
}


class ConstructionError(ValueError): pass


def validate_milestone(d):
    if not (d.get("name") or "").strip(): raise ConstructionError("a milestone name is required")
    if d.get("phase") not in PHASES: raise ConstructionError(f"phase must be one of {PHASES}")
    for k in ("planned_date", "actual_date"):
        v = d.get(k)
        if v:
            try: dt.date.fromisoformat(v)
            except ValueError: raise ConstructionError(f"{k} must be a date (YYYY-MM-DD)")
    if not d.get("planned_date"): raise ConstructionError("a planned date is required")
    p = d.get("percent", 0)
    if p is None or not (0 <= p <= 100): raise ConstructionError("percent must be between 0 and 100")
    if d.get("actual_date") and p < 100: raise ConstructionError("a milestone with an actual date must be 100% complete")


def mstate(m, today=None):
    today = today or dt.date.today()
    if m.percent >= 100: 
        late = bool(m.actual_date and m.planned_date and m.actual_date > m.planned_date)
        return "done late" if late else "done"
    if dt.date.fromisoformat(m.planned_date) < today: return "delayed"
    return "in progress" if m.percent > 0 else "planned"


def dashboard(ms, today=None):
    today = today or dt.date.today()
    items = [{"id": m.id, "name": m.name, "phase": m.phase, "planned_date": m.planned_date, "actual_date": m.actual_date, "percent": m.percent,
              "state": mstate(m, today), "note": m.note} for m in sorted(ms, key=lambda m: (m.planned_date, m.id))]
    n = len(items); overall = round(sum(i["percent"] for i in items) / n, 1) if n else 0.0
    by_phase = {}
    for ph in PHASES:
        xs = [i for i in items if i["phase"] == ph]
        if xs: by_phase[ph] = {"count": len(xs), "percent": round(sum(i["percent"] for i in xs) / len(xs), 1)}
    delayed = [i for i in items if i["state"] == "delayed"]
    return {"overall_percent": overall, "count": n, "delayed": len(delayed), "done": sum(1 for i in items if i["state"].startswith("done")),
            "by_phase": by_phase, "milestones": items,
            "flags": [f"{i['name']} was due {i['planned_date']} and is {i['percent']:g}% complete" for i in delayed]}


def checklist(stage, rows):
    """Merge the template for a stage with stored state; rows = ChecklistItem list for the stage."""
    byc = {r.code: r for r in rows}; out = []
    for code, text, req in TEMPLATES.get(stage, []):
        r = byc.get(code)
        out.append({"code": code, "text": text, "required": req, "custom": False, "done": bool(r and r.done), "done_by": r.done_by if r else None,
                    "done_at": str(r.done_at) if r and r.done_at else None, "note": r.note if r else None, "id": r.id if r else None})
    for r in rows:
        if r.custom: out.append({"code": r.code, "text": r.text, "required": r.required, "custom": True, "done": r.done, "done_by": r.done_by,
                                 "done_at": str(r.done_at) if r.done_at else None, "note": r.note, "id": r.id})
    req = [x for x in out if x["required"]]
    return {"stage": stage, "items": out, "required_total": len(req), "required_done": sum(1 for x in req if x["done"]),
            "ready": all(x["done"] for x in req), "outstanding": [x["code"] + " " + x["text"] for x in req if not x["done"]]}


INSPECTION_TEMPLATES = {
    "site_general": ["Site boundary and hoarding as per plan", "Erosion and sediment controls in place", "Construction waste segregated and labelled", "Dust suppression measures active", "Safe storage of hazardous materials"],
    "materials": ["Delivered materials match approved submittals", "EPD / test certificates on file for delivered lots", "Recycled-content declarations received", "Storage protects materials from moisture and damage"],
    "waste": ["Waste streams separated on site", "Consignment tickets match the waste register", "Hazardous waste manifested and stored securely"],
    "commissioning": ["Equipment installed as designed", "Functional tests witnessed and recorded", "Meters installed and reading", "O&M documents handed over"],
}
RESULTS = ("pass", "fail", "na")


def check_inspection(kind, results):
    """results: [{item, result, note?}]. Returns (clean list, failed count)."""
    if kind is None and not results: return None, 0
    if kind not in INSPECTION_TEMPLATES: raise ConstructionError(f"kind must be one of {list(INSPECTION_TEMPLATES)}")
    items = INSPECTION_TEMPLATES[kind]; got = {}
    for r in results or []:
        if r.get("item") not in items: raise ConstructionError(f"unknown checklist item {r.get('item')!r} for {kind}")
        if r.get("result") not in RESULTS: raise ConstructionError(f"result must be one of {RESULTS}")
        if r["result"] == "fail" and len((r.get("note") or "").strip()) < 3: raise ConstructionError(f"a failed item needs a note: {r['item']}")
        got[r["item"]] = {"item": r["item"], "result": r["result"], "note": (r.get("note") or "").strip() or None}
    missing = [i for i in items if i not in got]
    if missing: raise ConstructionError(f"every item needs a result; missing: {missing[0]}" + (f" and {len(missing) - 1} more" if len(missing) > 1 else ""))
    out = [got[i] for i in items]; return out, sum(1 for r in out if r["result"] == "fail")
