"""Green finance readiness: test a building against a lender / programme's criteria. Programmes are entered by an administrator; none are shipped."""
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}
INDICATORS = ("eui", "water_intensity", "operational_carbon", "waste_diversion", "renewable_share", "occupant_satisfaction", "embodied_carbon")
BASES = ("measured", "calculated", "design_estimate", "self_reported")


class FinanceError(ValueError): pass


def validate_programme(d):
    if not (d.get("name") or "").strip(): raise FinanceError("a programme name is required")
    if not (d.get("provider") or "").strip(): raise FinanceError("name the lender or programme provider")
    cr = d.get("criteria")
    if not isinstance(cr, list) or not cr: raise FinanceError("add at least one criterion")
    for c in cr:
        k = c.get("kind")
        if k == "certificate":
            if not isinstance(c.get("ratings"), list) or not c["ratings"] or any(not isinstance(r, str) for r in c["ratings"]): raise FinanceError("a certificate criterion needs a list of acceptable ratings")
        elif k == "indicator":
            if c.get("indicator") not in INDICATORS: raise FinanceError(f"indicator must be one of {list(INDICATORS)}")
            if c.get("op") not in OPS: raise FinanceError(f"op must be one of {list(OPS)}")
            v = c.get("value")
            if isinstance(v, bool) or not isinstance(v, (int, float)): raise FinanceError("value must be a number")
            if c.get("min_basis") is not None and c["min_basis"] not in BASES: raise FinanceError(f"min_basis must be one of {BASES}")
        elif k == "climate":
            if c.get("max_level") not in ("low", "moderate", "high", "very_high"): raise FinanceError("climate criterion needs max_level (low, moderate, high, very_high)")
        else: raise FinanceError("criterion kind must be certificate, indicator or climate")


def evaluate(programme, certificate, results, climate_levels):
    """certificate: {rating,status}|None; results: {indicator: (value, unit, basis)}; climate_levels: {hazard: level}. Returns per-criterion outcomes."""
    out = []; levels = ("low", "moderate", "high", "very_high")
    for c in programme["criteria"]:
        if c["kind"] == "certificate":
            ok = bool(certificate and certificate["status"] == "Active" and certificate["rating"] in c["ratings"])
            out.append({"criterion": f"Active certificate rated {' / '.join(c['ratings'])}", "met": ok, "actual": f"{certificate['rating']} ({certificate['status']})" if certificate else "none"})
        elif c["kind"] == "indicator":
            r = results.get(c["indicator"]); label = f"{c['indicator']} {c['op']} {c['value']:g}" + (f" (basis at least {c['min_basis']})" if c.get("min_basis") else "")
            if not r: out.append({"criterion": label, "met": False, "actual": "no result recorded"}); continue
            v, unit, basis = r; ok = OPS[c["op"]](v, c["value"])
            if ok and c.get("min_basis") and BASES.index(basis) > BASES.index(c["min_basis"]): ok = False
            out.append({"criterion": label, "met": ok, "actual": f"{round(v, 2)} {unit} ({basis})"})
        else:
            worst = max(climate_levels.values(), key=levels.index) if climate_levels else None
            ok = worst is not None and levels.index(worst) <= levels.index(c["max_level"])
            out.append({"criterion": f"no hazard above {c['max_level'].replace('_', ' ')}", "met": ok, "actual": (f"highest {worst.replace('_', ' ')}" if worst else "no hazards assessed")})
    met = sum(1 for o in out if o["met"])
    return {"programme": programme["name"], "provider": programme["provider"], "criteria": out, "met": met, "total": len(out), "eligible": met == len(out)}
