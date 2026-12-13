"""Framework addenda: apply a change set to a version's content, and preview what it does to applications in progress."""
import datetime as dt
from types import SimpleNamespace as NS
from .scoring import score

OPS = ("edit_credit", "add_credit", "remove_credit", "set_levels", "set_validity")
EDITABLE = ("name", "mandatory", "max_points", "category")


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
            cr[c["code"]] = {k: c[k] for k in ("code", "category", "name", "mandatory", "max_points")}; order.append(c["code"])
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


def _cobj(c, i): return NS(id=i, code=c["code"], mandatory=c["mandatory"], max_points=c["max_points"])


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
