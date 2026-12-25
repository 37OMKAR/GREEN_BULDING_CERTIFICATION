"""Scoring engine: rules are data (credits + levels). Prerequisites evaluated separately.
Credits whose assessment is "Not applicable" (condition not met by the building) are left out of both prerequisites and points.
A credit with alternative compliance paths is capped by the chosen path's maximum."""
NA = "Not applicable"


def cap_for(c, a):
    cap = c.max_points
    paths = getattr(c, "paths", None)
    if paths and a is not None and getattr(a, "path", None):
        p = next((p for p in paths if p.get("code") == a.path), None)
        if p is not None: cap = min(cap, p.get("max_points", cap))
    return cap


def score(credits, assessments, levels, final, rules=None):
    by = {a.credit_id: a for a in assessments}
    pts = lambda a: (a.awarded_points if final else a.claimed_points) or 0
    ok = lambda a: a is not None and (a.decision == "Accepted" if final else a.claimed_points >= 0)
    prereq, total, per, na = [], 0.0, [], []
    caps = (rules or {}).get("category_caps") or {}; cat_sum = {}
    for c in credits:
        a = by.get(c.id)
        if a is not None and a.decision == NA: na.append(c.code); continue
        if c.mandatory:
            met = bool(a and (a.decision == "Accepted" if final else a.decision not in ("Ineligible", "Rejected")))
            if met and getattr(c, "paths", None) and not getattr(a, "path", None): met = False      # a path must be chosen
            prereq.append({"credit": c.code, "met": met})
        else:
            p = min(pts(a), cap_for(c, a)) if a and ok(a) else 0
            total += p; per.append({"credit": c.code, "points": p, "max": cap_for(c, a)}); cat_sum[c.category] = cat_sum.get(c.category, 0.0) + p
    all_met = all(p["met"] for p in prereq)
    rating = None; extra = {}
    capped = {k: {"claimed": round(v, 4), "cap": caps[k]} for k, v in cat_sum.items() if k in caps and v > caps[k]}
    for k, d in capped.items(): total -= d["claimed"] - d["cap"]
    total = round(total, 4)      # decimal awards that add up to a threshold must reach it (14.7 + 5.6 + 9.7 is 29.999999999999996 in binary)
    if capped: extra["category_caps_applied"] = capped
    percent = bool(levels) and all(l.get("unit") == "percent" for l in levels)
    value = total
    if percent:
        # Percentile systems (GRIHA): points awarded over the points that apply to the project. Not-applicable credits leave the denominator;
        # credits in the "Innovation" category are bonus points: they count in the numerator only.
        denom = sum(c.max_points for c in credits if not c.mandatory and c.category != "Innovation" and not (by.get(c.id) is not None and by[c.id].decision == NA))
        value = round(total / denom * 100, 2) if denom else 0.0
        extra.update({"percentile": value, "applicable_points": denom})
    if all_met:
        for lv in sorted(levels, key=lambda l: l["min_points"]):
            if value >= lv["min_points"]: rating = lv["name"]
    return {"prerequisites": prereq, "prerequisites_met": all_met, "points": per, "not_applicable": na,
            "total_points": total, "rating": rating, "basis": "final" if final else "indicative", **extra}
