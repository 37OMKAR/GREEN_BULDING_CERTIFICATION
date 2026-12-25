"""Whole-life carbon from what is recorded: embodied stages plus one year of operational carbon multiplied by an assumed lifetime.
Nothing missing is estimated; a stage with no record is reported as missing and left out of the total."""
from __future__ import annotations

STAGES = [("A1-A3", "Materials: extraction and manufacture"), ("A4", "Transport to site"), ("A5", "Construction on site"), ("C1-C4", "End of life")]
MIN_YEARS, MAX_YEARS = 10, 150


def build(embodied_total, by_stage, annual_operational, years: int, area_m2=None):
    """embodied_total / by_stage from the latest embodied result (by_stage may be None for older records); annual_operational only if the caller confirmed it is one year."""
    rows = []; missing = []
    if embodied_total is not None and not by_stage:
        rows.append({"stage": "embodied", "label": "Embodied carbon (stage split not stored)", "tco2e": round(embodied_total, 3)})
    else:
        have = dict(by_stage or {})
        for k, name in STAGES:
            v = have.pop(k, None); rows.append({"stage": k, "label": name, "tco2e": None if v is None else round(v, 3)})
            if v is None: missing.append(f"{k} {name.lower()}")
        rows += [{"stage": k, "label": f"Stage {k}", "tco2e": round(v, 3)} for k, v in sorted(have.items())]
    op = None if annual_operational is None else round(annual_operational * years, 3)
    rows.append({"stage": "operation", "label": f"Operation over {years} years", "tco2e": op})
    if op is None: missing.append("operational carbon for one year")
    missing.append("maintenance, repair and replacement (B1-B5) unless recorded above")
    total = round(sum(r["tco2e"] for r in rows if r["tco2e"] is not None), 3) if any(r["tco2e"] is not None for r in rows) else None
    return {"years": years, "rows": rows, "total_tco2e": total, "kgco2e_per_m2": round(total * 1000 / area_m2, 1) if total is not None and area_m2 else None, "missing": missing,
            "assumptions": ["Operational emissions are the same every year: no grid decarbonisation, weather or occupancy change.", "Offsets and avoided emissions are not subtracted."]}
