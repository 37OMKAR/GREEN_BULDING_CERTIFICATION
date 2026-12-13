"""Climate risk screening score and adaptation planning. Screening only: it summarises the indicators already recorded and never invents hazard data."""
LEVELS = ("low", "moderate", "high", "very_high")
POINTS = {"low": 1, "moderate": 2, "high": 3, "very_high": 4}
STATUSES = ("planned", "in_progress", "done", "dropped")
HAZARDS = ("flood", "heat", "cyclone", "coastal", "landslide", "water_stress", "air_quality", "biodiversity")


class ResilienceError(ValueError): pass


def validate_action(d):
    if d.get("hazard") not in HAZARDS: raise ResilienceError(f"hazard must be one of {HAZARDS}")
    if len((d.get("action") or "").strip()) < 5: raise ResilienceError("describe the action (at least 5 characters)")
    if d.get("status", "planned") not in STATUSES: raise ResilienceError(f"status must be one of {STATUSES}")
    c = d.get("cost")
    if c is not None and (isinstance(c, bool) or not isinstance(c, (int, float)) or c < 0): raise ResilienceError("cost must be 0 or more")
    if d.get("due"):
        import datetime as dt
        try: dt.date.fromisoformat(d["due"])
        except ValueError: raise ResilienceError("due must be a date (YYYY-MM-DD)")


def assess(highest, actions):
    """highest: {hazard: level} for hazards that have indicators; actions: AdaptationAction-like rows."""
    cover = len(highest); n = len(HAZARDS)
    per = {}
    for h in HAZARDS:
        lv = highest.get(h)
        mine = [a for a in actions if a.hazard == h and a.status != "dropped"]
        per[h] = {"level": lv, "points": POINTS.get(lv), "actions": len(mine), "actions_done": sum(1 for a in mine if a.status == "done"),
                  "addressed": bool(lv in ("high", "very_high") and any(a.status in ("in_progress", "done") for a in mine)) if lv in ("high", "very_high") else None}
    risky = [h for h, v in per.items() if v["level"] in ("high", "very_high")]
    unaddressed = [h for h in risky if not per[h]["addressed"]]
    score = round(100 * sum(POINTS[l] for l in highest.values()) / (4 * cover), 0) if cover else None
    band = None if score is None else "low" if score < 35 else "moderate" if score < 60 else "high" if score < 80 else "very high"
    flags = []
    if cover < n: flags.append(f"{n - cover} of {n} hazards still require assessment, so the score is incomplete")
    for h in unaddressed: flags.append(f"{h.replace('_', ' ')} is {per[h]['level'].replace('_', ' ')} with no adaptation action in progress")
    return {"risk_score": score, "risk_band": band, "hazards_assessed": cover, "hazards_total": n, "hazards": per, "high_risk_hazards": risky, "unaddressed": unaddressed,
            "resilience_pct": round(100 * (len(risky) - len(unaddressed)) / len(risky), 0) if risky else None, "flags": flags,
            "method": "mean of the highest recorded level per assessed hazard (low=1 … very high=4), scaled to 0-100; indicators of different evidence types are not averaged",
            "disclaimer": "Screening only; supplements, and does not replace, engineering assessment and framework criteria."}
