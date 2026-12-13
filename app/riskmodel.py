"""Climate risk matrix. Likelihood comes from recorded indicators (highest level per hazard); consequence is entered by a person with a reason.
Controls reduce likelihood only by steps the user declares on a DONE adaptation action. Nothing here is a hazard measurement; it is a transparent 4x4 screening."""
from .resilience import LEVELS, POINTS, HAZARDS

class RiskError(ValueError): pass

def band(score):
    return None if score is None else "low" if score <= 3 else "moderate" if score <= 6 else "high" if score <= 9 else "very_high"

def validate_input(d):
    c = d.get("consequence")
    if isinstance(c, bool) or not isinstance(c, int) or not 1 <= c <= 4: raise RiskError("consequence must be a whole number 1 (minor) to 4 (severe)")
    if len((d.get("rationale") or "").strip()) < 10: raise RiskError("give a rationale for the consequence rating (at least 10 characters)")

def validate_steps(n):
    if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 2: raise RiskError("reduction_steps must be 0, 1 or 2 likelihood levels")

def assess(highest, consequences, actions):
    """highest {hazard: level}; consequences {hazard: (int, rationale)}; actions rows with hazard/status/reduction_steps."""
    out = {}
    for h in HAZARDS:
        lv = highest.get(h); cq = consequences.get(h)
        if lv is None: out[h] = {"state": "no_data", "note": "no recorded indicator or approved-layer result; not scored (no data is not low risk)"}; continue
        L = POINTS[lv]
        if cq is None: out[h] = {"state": "needs_consequence", "likelihood": L, "level": lv, "note": "enter a consequence rating to score this hazard"}; continue
        C, why = cq; steps = min(2, sum(int(a.reduction_steps or 0) for a in actions if a.hazard == h and a.status == "done"))
        Lr = max(1, L - steps); inh = L * C; res = Lr * C
        out[h] = {"state": "scored", "level": lv, "likelihood": L, "consequence": C, "rationale": why, "inherent_score": inh, "inherent_band": band(inh),
                  "controls_steps": steps, "residual_likelihood": Lr, "residual_score": res, "residual_band": band(res)}
    scored = [v for v in out.values() if v["state"] == "scored"]
    worst = max(scored, key=lambda v: v["residual_score"]) if scored else None
    worst_h = next((h for h, v in out.items() if v is worst), None)
    return {"hazards": out, "overall_band": worst["residual_band"] if worst else None, "driving_hazard": worst_h,
            "scored": len(scored), "not_scored": len(HAZARDS) - len(scored),
            "assumptions": ["likelihood = highest recorded indicator level per hazard (1 low .. 4 very high)", "consequence is a human judgement 1..4 with a recorded rationale",
                            "score = likelihood x consequence; bands: 1-3 low, 4-6 moderate, 8-9 high, 12-16 very high", "only DONE actions with user-declared reduction_steps (max 2 levels in total per hazard) lower likelihood",
                            "overall band is the worst scored hazard, not an average", "hazards without data are not scored and never counted as low"],
            "disclaimer": "Screening only; supplements, and does not replace, engineering assessment and framework criteria."}
