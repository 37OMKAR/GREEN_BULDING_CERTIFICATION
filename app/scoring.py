"""Scoring engine: rules are data (credits + levels). Prerequisites evaluated separately."""
def score(credits, assessments, levels, final):
    by = {a.credit_id: a for a in assessments}
    pts = lambda a: (a.awarded_points if final else a.claimed_points) or 0
    ok = lambda a: a is not None and (a.decision == "Accepted" if final else a.claimed_points >= 0)
    prereq, total, per = [], 0.0, []
    for c in credits:
        a = by.get(c.id)
        if c.mandatory:
            prereq.append({"credit": c.code, "met": bool(a and (a.decision == "Accepted" if final else a.decision != "Ineligible"))})
        else:
            p = min(pts(a), c.max_points) if a and ok(a) else 0
            total += p; per.append({"credit": c.code, "points": p, "max": c.max_points})
    all_met = all(p["met"] for p in prereq)
    rating = None
    if all_met:
        for lv in sorted(levels, key=lambda l: l["min_points"]):
            if total >= lv["min_points"]: rating = lv["name"]
    return {"prerequisites": prereq, "prerequisites_met": all_met, "points": per,
            "total_points": total, "rating": rating, "basis": "final" if final else "indicative"}
