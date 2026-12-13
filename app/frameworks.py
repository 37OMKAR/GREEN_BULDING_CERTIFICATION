"""Framework addenda: apply a change set to a version's content, and preview what it does to applications in progress."""
import datetime as dt
from types import SimpleNamespace as NS
from .scoring import score

OPS = ("edit_credit", "add_credit", "remove_credit", "set_levels", "set_validity")
EDITABLE = ("name", "mandatory", "max_points", "category", "condition", "paths", "meta")


def state(v, today=None):
    """draft | scheduled | in_force | ended"""
    today = (today or dt.date.today()).isoformat()
    if not v.published: return "draft"
    if v.effective_from and today < v.effective_from: return "scheduled"
    if v.effective_until and today > v.effective_until: return "ended"
    return "in_force"


def check_date(d, label):
    try: return dt.date.fromisoformat(d)
    except (TypeError, ValueError): raise ValueError(f"{label} must be YYYY-MM-DD")


def apply_changes(credits, levels, validity, changes):
    """credits: [{code,category,name,mandatory,max_points}]. Returns (credits, levels, validity); raises ValueError on a bad change."""
    cr = {c["code"]: dict(c) for c in credits}; order = [c["code"] for c in credits]; levels = [dict(l) for l in levels]
    if not changes: raise ValueError("an addendum needs at least one change")
    seen_remove = set()
    for n, ch in enumerate(changes, 1):
        op = ch.get("op"); at = f"change {n}"
        if op not in OPS: raise ValueError(f"{at}: op must be one of {OPS}")
        if op == "edit_credit":
            code = ch.get("code")
            if code not in cr: raise ValueError(f"{at}: credit {code} does not exist in this version")
            ed = {k: ch[k] for k in EDITABLE if k in ch}
            if not ed: raise ValueError(f"{at}: nothing to edit (allowed: {EDITABLE})")
            if "max_points" in ed and (not isinstance(ed["max_points"], (int, float)) or ed["max_points"] < 0): raise ValueError(f"{at}: max_points must be a number >= 0")
            if "mandatory" in ed and not isinstance(ed["mandatory"], bool): raise ValueError(f"{at}: mandatory must be true or false")
            cr[code].update(ed)
        elif op == "add_credit":
            c = ch.get("credit") or {}
            miss = [k for k in ("code", "category", "name", "mandatory", "max_points") if k not in c]
            if miss: raise ValueError(f"{at}: credit is missing {miss}")
            if c["code"] in cr: raise ValueError(f"{at}: credit {c['code']} already exists")
            if not isinstance(c["max_points"], (int, float)) or c["max_points"] < 0: raise ValueError(f"{at}: max_points must be a number >= 0")
            cr[c["code"]] = {k: c[k] for k in ("code", "category", "name", "mandatory", "max_points", "condition", "paths", "meta") if k in c}; order.append(c["code"])
        elif op == "remove_credit":
            code = ch.get("code")
            if code not in cr: raise ValueError(f"{at}: credit {code} does not exist in this version")
            del cr[code]; order.remove(code); seen_remove.add(code)
        elif op == "set_levels":
            lv = ch.get("levels")
            if not isinstance(lv, list) or not lv or any(not isinstance(l, dict) or "name" not in l or not isinstance(l.get("min_points"), (int, float)) for l in lv): raise ValueError(f"{at}: levels must be a list of {{name, min_points}}")
            levels = [dict(l) for l in lv]
        elif op == "set_validity":
            y = ch.get("validity_years")
            if y is not None and (not isinstance(y, int) or y <= 0 or y > 50): raise ValueError(f"{at}: validity_years must be a whole number of years or null")
            validity = y
    if not cr: raise ValueError("the amended version would have no credits")
    return [cr[c] for c in order], levels, validity


def diff(old, new, old_levels, new_levels, old_validity, new_validity):
    o = {c["code"]: c for c in old}; n = {c["code"]: c for c in new}; out = []
    for code in n:
        if code not in o: out.append({"credit": code, "change": "added", "to": {k: n[code][k] for k in ("name", "mandatory", "max_points")}})
        else:
            ch = {k: {"from": o[code][k], "to": n[code][k]} for k in EDITABLE if o[code].get(k) != n[code].get(k)}
            if ch: out.append({"credit": code, "change": "edited", "fields": ch})
    for code in o:
        if code not in n: out.append({"credit": code, "change": "removed"})
    if old_levels != new_levels: out.append({"change": "levels", "from": old_levels, "to": new_levels})
    if old_validity != new_validity: out.append({"change": "validity_years", "from": old_validity, "to": new_validity})
    return out


def _cobj(c, i): return NS(id=i, code=c["code"], category=c.get("category"), mandatory=c["mandatory"], max_points=c["max_points"], paths=c.get("paths"), condition=c.get("condition"))


def preview_application(old_credits_db, old_levels, assessments, new_credits, new_levels):
    """Re-score one application against the amended content (claims carried by credit code, capped at the new maximum)."""
    old_code = {c.id: c.code for c in old_credits_db}; claims = {old_code[a.credit_id]: (a.claimed_points or 0) for a in assessments if a.credit_id in old_code}
    dec = {old_code[a.credit_id]: a.decision for a in assessments if a.credit_id in old_code}
    o_asm = [NS(credit_id=c.id, claimed_points=claims.get(c.code, 0), awarded_points=None, decision=dec.get(c.code, "Pending")) for c in old_credits_db]
    old = score(old_credits_db, o_asm, old_levels, final=False)
    ncs = [_cobj(c, i + 1) for i, c in enumerate(new_credits)]; n_asm = []
    lost = []; unmet = []; capped = []
    for nc, raw in zip(ncs, new_credits):
        cl = claims.get(nc.code)
        if cl is None: n_asm.append(NS(credit_id=nc.id, claimed_points=0, awarded_points=None, decision="Pending")); (unmet.append(nc.code) if nc.mandatory else None); continue
        capped_v = min(cl, nc.max_points)
        if capped_v < cl: capped.append({"credit": nc.code, "claimed": cl, "capped_to": capped_v})
        n_asm.append(NS(credit_id=nc.id, claimed_points=capped_v, awarded_points=None, decision=dec.get(nc.code, "Pending")))
    new_codes = {c["code"] for c in new_credits}
    lost = [{"credit": k, "claimed": v} for k, v in claims.items() if k not in new_codes and v > 0]
    new = score(ncs, n_asm, new_levels, final=False)
    # a credit added as mandatory has no assessment yet: the prerequisite is not met until it is decided
    return {"old": {"points": old["total_points"], "rating": old["rating"], "prerequisites_met": old["prerequisites_met"]},
            "new": {"points": new["total_points"], "rating": new["rating"], "prerequisites_met": new["prerequisites_met"] and not unmet},
            "points_lost_to_removed_credits": lost, "claims_capped": capped, "new_mandatory_credits": unmet, "rating_changes": old["rating"] != new["rating"]}


# ---------------------------------------------------------------- editor support
def validate(meta, credits):
    """Check a framework version's content as the visual editor shows it. Returns (problems, summary). Errors block publishing; warnings do not."""
    P = []
    def err(m, code=None): P.append({"level": "error", "message": m, "credit": code})
    def warn(m, code=None): P.append({"level": "warning", "message": m, "credit": code})
    if not credits: err("the version has no credits")
    seen = {}
    for c in credits:
        code = (c.get("code") or "").strip()
        if not code: err("a credit has no code"); continue
        if code in seen: err(f"credit code {code} is used more than once", code)
        seen[code] = c
        if not (c.get("name") or "").strip(): err("credit has no name", code)
        if not (c.get("category") or "").strip(): err("credit has no category", code)
        mp = c.get("max_points")
        if not isinstance(mp, (int, float)) or isinstance(mp, bool) or mp < 0: err("max points must be a number of 0 or more", code); continue
        if c.get("mandatory") and mp != 0: warn("a prerequisite does not earn points; its max points are ignored in scoring", code)
        if not c.get("mandatory") and mp == 0: warn("this credit can never earn points", code)
        for m in check_rules(c.get("condition"), c.get("paths"), mp): err(m, code)
    avail = sum(c["max_points"] for c in credits if not c.get("mandatory") and isinstance(c.get("max_points"), (int, float)) and c["max_points"] > 0)
    if credits and not any(c.get("mandatory") for c in credits): warn("no prerequisites (mandatory credits) are defined")
    if not meta.get("building_types"): err("choose at least one building type")
    y = meta.get("validity_years")
    if y is not None and (not isinstance(y, int) or y <= 0 or y > 50): err("validity must be a whole number of years between 1 and 50, or empty for no expiry")
    lv = meta.get("levels") or []
    if not lv: err("define at least one rating level")
    names = set()
    for l in lv:
        n = (l.get("name") or "").strip()
        if not n: err("a rating level has no name"); continue
        if n in names: err(f"rating level {n} appears twice")
        names.add(n)
        m = l.get("min_points")
        if not isinstance(m, (int, float)) or isinstance(m, bool) or m < 0: err(f"level {n}: minimum points must be 0 or more"); continue
        if m > avail: err(f"level {n} needs {m:g} points but only {avail:g} can be earned, so it can never be awarded")
        if m == 0: warn(f"level {n} starts at 0 points, so anyone meeting the prerequisites gets it")
    mins = sorted(l["min_points"] for l in lv if isinstance(l.get("min_points"), (int, float)))
    if len(mins) != len(set(mins)): err("two rating levels have the same minimum points")
    cats = {}
    for c in credits:
        if not c.get("mandatory") and isinstance(c.get("max_points"), (int, float)): cats[c.get("category") or "(none)"] = cats.get(c.get("category") or "(none)", 0) + c["max_points"]
    summary = {"credits": len(credits), "prerequisites": sum(1 for c in credits if c.get("mandatory")), "points_available": avail, "by_category": cats,
               "levels": [{"name": l.get("name"), "min_points": l.get("min_points"), "percent_of_available": round(100 * l["min_points"] / avail, 1) if avail and isinstance(l.get("min_points"), (int, float)) else None} for l in sorted(lv, key=lambda l: l.get("min_points") if isinstance(l.get("min_points"), (int, float)) else 0)]}
    return P, summary


# ---- conditional credits and alternative compliance paths (SCR-001) ----
COND_KEYS = ("categories", "min_area", "max_area", "min_floors", "max_floors", "stages")


def check_rules(condition, paths, max_points=0):
    """Return a list of problems with a credit's condition and paths (empty when fine)."""
    P = []
    if condition is not None:
        if not isinstance(condition, dict): return ["condition must be an object"]
        bad = [k for k in condition if k not in COND_KEYS]
        if bad: P.append(f"unknown condition keys {bad} (allowed: {list(COND_KEYS)})")
        for k in ("categories", "stages"):
            if k in condition and (not isinstance(condition[k], list) or not condition[k] or any(not isinstance(x, str) for x in condition[k])): P.append(f"{k} must be a non-empty list of text values")
        for k in ("min_area", "max_area", "min_floors", "max_floors"):
            if k in condition and (isinstance(condition[k], bool) or not isinstance(condition[k], (int, float)) or condition[k] < 0): P.append(f"{k} must be a number of 0 or more")
        for lo, hi in (("min_area", "max_area"), ("min_floors", "max_floors")):
            if isinstance(condition.get(lo), (int, float)) and isinstance(condition.get(hi), (int, float)) and condition[lo] > condition[hi]: P.append(f"{lo} is above {hi}, so the credit would never apply")
    if paths is not None:
        if not isinstance(paths, list) or len(paths) < 2: return P + ["alternative paths need at least two options"]
        seen = set()
        for p in paths:
            if not isinstance(p, dict) or not str(p.get("code", "")).strip() or not str(p.get("name", "")).strip(): P.append("every path needs a code and a name"); continue
            if p["code"] in seen: P.append(f"path code {p['code']} is used twice")
            seen.add(p["code"])
            mp = p.get("max_points", max_points)
            if isinstance(mp, bool) or not isinstance(mp, (int, float)) or mp < 0 or mp > max_points: P.append(f"path {p['code']}: max_points must be between 0 and the credit's {max_points:g}")
    return P


def applies(condition, b):
    """(applicable, reason). b needs category, built_up_area, floors, stage."""
    if not condition: return True, None
    cats = condition.get("categories")
    if cats and b.category not in cats: return False, f"applies to {', '.join(cats)} buildings only"
    st = condition.get("stages")
    if st and (b.stage or "design") not in st: return False, f"applies at stage {', '.join(st)} only"
    a = b.built_up_area or 0; f = b.floors or 0
    if condition.get("min_area") is not None and a < condition["min_area"]: return False, f"applies from {condition['min_area']:g} m² built-up area"
    if condition.get("max_area") is not None and a > condition["max_area"]: return False, f"applies up to {condition['max_area']:g} m² built-up area"
    if condition.get("min_floors") is not None and f < condition["min_floors"]: return False, f"applies from {condition['min_floors']:g} floors"
    if condition.get("max_floors") is not None and f > condition["max_floors"]: return False, f"applies up to {condition['max_floors']:g} floors"
    return True, None


LIFECYCLES = ("imported", "under_validation", "validated", "suspended", "superseded")


def enabled(v):
    """A version can take new certification applications only when it is published, validated and in force."""
    return bool(v.published) and v.lifecycle == "validated" and state(v) == "in_force"


def check_scoring_rules(rules):
    """Declarative scoring rules only: {"category_caps": {category: points}}. Anything else is refused (no expressions are ever evaluated)."""
    if rules is None: return []
    if not isinstance(rules, dict): return ["rules must be an object"]
    bad = [k for k in rules if k != "category_caps"]
    if bad: return [f"unknown rule keys {bad} (allowed: ['category_caps'])"]
    caps = rules.get("category_caps", {})
    if not isinstance(caps, dict) or any(not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for k, v in caps.items()): return ["category_caps must map category names to a number of 0 or more"]
    return []


def integrity(meta, credits, rules=None, validation=None):
    """Structural integrity report for a version: totals, duplicates, caps that name no category, and the source-vs-calculated discrepancy."""
    problems, _ = validate(meta, credits)
    codes = [c.get("code") for c in credits]
    cats = {c.get("category") for c in credits}
    calc = sum(c["max_points"] for c in credits if not c.get("mandatory") and not str(c.get("name", "")).startswith("LEED for Neighborhood") and isinstance(c.get("max_points"), (int, float)))
    out = {"calculated_total": calc, "credit_count": len(credits), "prerequisite_count": sum(1 for c in credits if c.get("mandatory")), "duplicate_codes": sorted({x for x in codes if codes.count(x) > 1}),
           "errors": [p["message"] for p in problems if p["level"] == "error"], "rule_problems": check_scoring_rules(rules)}
    for k in (rules or {}).get("category_caps", {}):
        if k not in cats: out["rule_problems"].append(f"category cap names unknown category {k}")
    src = (validation or {}).get("source_total")
    out["source_total"] = src; out["discrepancy"] = None if src is None else calc - src
    out["ok"] = not (out["errors"] or out["duplicate_codes"] or out["rule_problems"]) and out["discrepancy"] in (None, 0)
    return out


META_KEYS = {"objective": str, "evidence_requirements": list, "accepted_evidence": list, "references": list, "effective_date": str, "depends_on": list}


def check_meta(meta):
    if meta is None: return []
    if not isinstance(meta, dict): return ["meta must be an object"]
    P = [f"unknown meta key {k}" for k in meta if k not in META_KEYS]
    for k, t in META_KEYS.items():
        if k in meta and not isinstance(meta[k], t): P.append(f"meta.{k} must be {'text' if t is str else 'a list'}")
        elif k in meta and t is list and any(not isinstance(x, str) for x in meta[k]): P.append(f"meta.{k} must be a list of text values")
    return P


def compare(a_credits, b_credits, a_levels, b_levels):
    """Differences between two versions' credits and levels, keyed by credit code."""
    A = {c["code"]: c for c in a_credits}; B = {c["code"]: c for c in b_credits}; keys = ("category", "name", "mandatory", "max_points", "condition", "paths")
    changed = []
    for code in A.keys() & B.keys():
        d = {k: [A[code].get(k), B[code].get(k)] for k in keys if A[code].get(k) != B[code].get(k)}
        if d: changed.append({"code": code, "changes": d})
    pa = sum(c["max_points"] for c in a_credits if not c["mandatory"]); pb = sum(c["max_points"] for c in b_credits if not c["mandatory"])
    return {"added": sorted(B.keys() - A.keys()), "removed": sorted(A.keys() - B.keys()), "changed": sorted(changed, key=lambda x: x["code"]),
            "levels_changed": a_levels != b_levels, "points": {"a": pa, "b": pb}}
