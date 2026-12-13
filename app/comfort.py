"""Occupant comfort surveys: anonymous responses via a public link, aggregated per question and zone."""
QUESTIONS = {
    "thermal": "Thermal comfort (temperature)", "air_quality": "Air quality and freshness", "lighting": "Lighting and daylight",
    "acoustics": "Noise and acoustics", "cleanliness": "Cleanliness and maintenance", "overall": "Overall satisfaction with the space"}
SCALE = (1, 7)           # 1 very dissatisfied .. 7 very satisfied
SATISFIED_FROM = 5       # 5-7 counts as satisfied (acceptability target of 80% follows common comfort-survey practice)
TARGET_PCT = 80.0
MIN_GROUP = 5            # a zone with fewer responses is not shown separately, so nobody can be picked out


class SurveyError(ValueError): pass


def validate_response(scores, comment, zone, zones):
    if not isinstance(scores, dict) or not scores: raise SurveyError("answer at least one question")
    for k, v in scores.items():
        if k not in QUESTIONS: raise SurveyError(f"unknown question {k}")
        if isinstance(v, bool) or not isinstance(v, int) or not SCALE[0] <= v <= SCALE[1]: raise SurveyError(f"{k} must be a whole number from {SCALE[0]} to {SCALE[1]}")
    if comment is not None and len(comment) > 500: raise SurveyError("comment is limited to 500 characters")
    if zones and zone not in zones: raise SurveyError("choose one of the listed zones")


def _agg(rows):
    out = {}
    for k in QUESTIONS:
        vals = [r.scores[k] for r in rows if k in (r.scores or {})]
        if vals: out[k] = {"label": QUESTIONS[k], "n": len(vals), "mean": round(sum(vals) / len(vals), 2), "satisfied_pct": round(100 * sum(1 for v in vals if v >= SATISFIED_FROM) / len(vals), 1)}
    return out


def results(rows, min_responses):
    n = len(rows); q = _agg(rows); zones = {}
    for z in sorted({r.zone for r in rows if r.zone}):
        zr = [r for r in rows if r.zone == z]
        zones[z] = {"responses": len(zr), **({"questions": _agg(zr)} if len(zr) >= MIN_GROUP else {"questions": None, "note": f"fewer than {MIN_GROUP} responses; not shown separately"})}
    ov = q.get("overall"); flags = []
    if n < min_responses: flags.append(f"only {n} of the {min_responses} responses needed for a valid result")
    for k, v in q.items():
        if v["satisfied_pct"] < TARGET_PCT and n >= min_responses: flags.append(f"{v['label']}: {v['satisfied_pct']}% satisfied, below the {TARGET_PCT:g}% target")
    return {"responses": n, "valid": n >= min_responses, "min_responses": min_responses, "questions": q, "zones": zones, "flags": flags,
            "satisfaction_pct": (ov["satisfied_pct"] if ov else None), "target_pct": TARGET_PCT, "scale": {"min": SCALE[0], "max": SCALE[1], "satisfied_from": SATISFIED_FROM}}
