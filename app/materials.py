"""Material / EPD catalogue rules and bill-of-quantities carbon roll-up."""
import datetime as dt

CATEGORIES = ("concrete", "cement", "steel", "aluminium", "timber", "glass", "masonry", "insulation", "finishes", "services", "roofing", "other")
UNITS = ("kg", "tonne", "m3", "m2", "m", "unit")
SOURCES = ("generic", "epd", "manufacturer_declaration")
STAGES = (("A1-A3", "gwp_a1_a3"), ("A4", "gwp_a4"), ("A5", "gwp_a5"), ("C1-C4", "gwp_c1_c4"))
EXPIRY_WARN_DAYS = 90


def validate(m):
    if not (m.get("name") or "").strip(): raise ValueError("name is required")
    if m["category"] not in CATEGORIES: raise ValueError(f"category must be one of {CATEGORIES}")
    if m["unit"] not in UNITS: raise ValueError(f"unit must be one of {UNITS}")
    if m["source"] not in SOURCES: raise ValueError(f"source must be one of {SOURCES}")
    for k in ("gwp_a1_a3", "gwp_a4", "gwp_a5", "gwp_c1_c4"):
        v = m.get(k)
        if v is not None and (v < 0 or v != v or v > 1e7): raise ValueError(f"{k} must be between 0 and 10,000,000 kgCO2e per unit")
    if m.get("gwp_a1_a3") is None: raise ValueError("gwp_a1_a3 (product-stage carbon per unit) is required")
    for k in ("recycled_content_pct",):
        if m.get(k) is not None and not 0 <= m[k] <= 100: raise ValueError("recycled_content_pct must be 0..100")
    if m.get("density_kg_m3") is not None and m["density_kg_m3"] <= 0: raise ValueError("density_kg_m3 must be positive")
    if m["source"] == "epd":
        if not (m.get("epd_number") or "").strip(): raise ValueError("an EPD-based entry needs the EPD registration number")
        if not m.get("epd_valid_until"): raise ValueError("an EPD-based entry needs its validity date")
    if m.get("epd_valid_until"):
        try: dt.date.fromisoformat(m["epd_valid_until"])
        except ValueError: raise ValueError("epd_valid_until must be YYYY-MM-DD")
    if m.get("epd_verified") and m["source"] != "epd": raise ValueError("only an EPD can be marked third-party verified")


def epd_state(m, today=None):
    today = today or dt.date.today()
    if m.source != "epd": return "generic" if m.source == "generic" else "declaration"
    left = (dt.date.fromisoformat(m.epd_valid_until) - today).days if m.epd_valid_until else None
    if left is None or left < 0: return "expired"
    if not m.epd_verified: return "unverified"
    return "expiring" if left <= EXPIRY_WARN_DAYS else "valid"


def mass_kg(m, qty):
    if m.unit == "kg": return qty
    if m.unit == "tonne": return qty * 1000
    if m.unit == "m3" and m.density_kg_m3: return qty * m.density_kg_m3
    return None


def rollup(lines, area_m2=None, today=None):
    """lines: [(BuildingMaterial, Material)] -> carbon by stage / category / material, data quality, recycled content."""
    stages = {k: 0.0 for k, _ in STAGES}; cover = {k: 0 for k, _ in STAGES}; by_cat = {}; by_mat = {}; q = {"valid": 0, "expiring": 0, "unverified": 0, "expired": 0, "declaration": 0, "generic": 0}
    flags = []; mass_total = 0.0; mass_rec = 0.0; mass_lines = 0; epd_tco2e = 0.0; epd_lines = 0
    for bm, m in lines:
        st = epd_state(m, today); q[st] += 1
        if st == "expired": flags.append(f"{m.name}: EPD {m.epd_number or ''} has expired; use a current EPD or accept generic data")
        elif st == "unverified": flags.append(f"{m.name}: EPD is not marked third-party verified")
        elif st == "expiring": flags.append(f"{m.name}: EPD expires on {m.epd_valid_until}")
        tot = 0.0
        for k, col in STAGES:
            f = getattr(m, col)
            if f is not None: v = bm.quantity * f / 1000.0; stages[k] += v; cover[k] += 1; tot += v
        if st in ("valid", "expiring"): epd_tco2e += tot; epd_lines += 1
        c = by_cat.setdefault(m.category, 0.0); by_cat[m.category] = c + tot
        r = by_mat.setdefault(m.id, {"material_id": m.id, "name": m.name, "category": m.category, "unit": m.unit, "quantity": 0.0, "tco2e": 0.0, "epd_state": st}); r["quantity"] += bm.quantity; r["tco2e"] += tot
        ms = mass_kg(m, bm.quantity); pct = bm.recycled_content_pct if bm.recycled_content_pct is not None else m.recycled_content_pct
        if ms and pct is not None: mass_total += ms; mass_rec += ms * pct / 100; mass_lines += 1
    n = len(lines); total = sum(stages.values())
    for k, _ in STAGES:
        if n and 0 < cover[k] < n: flags.append(f"{k}: data for {cover[k]} of {n} lines only; the total understates this stage")
    out = {"lines": n, "by_stage_tco2e": {k: round(v, 3) for k, v in stages.items() if cover[k]}, "stage_coverage": {k: f"{cover[k]}/{n}" for k, _ in STAGES if n},
           "total_tco2e": round(total, 3), "by_category_tco2e": {k: round(v, 3) for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])},
           "top_materials": sorted(({**v, "quantity": round(v["quantity"], 3), "tco2e": round(v["tco2e"], 3)} for v in by_mat.values()), key=lambda x: -x["tco2e"])[:10],
           "data_quality": q, "flags": flags, "recycled_content": None}
    if n: out["epd_coverage"] = {"lines_pct": round(100 * epd_lines / n, 1), "carbon_pct": round(100 * epd_tco2e / total, 1) if total > 0 else None,
                                 "note": "Share backed by a valid or expiring third-party verified EPD; the rest uses generic or unverified data."}
    if area_m2 and n: out["intensity_kgco2e_per_m2"] = round(total * 1000 / area_m2, 1)
    if mass_total > 0: out["recycled_content"] = {"pct_by_mass": round(100 * mass_rec / mass_total, 1), "lines_counted": mass_lines, "lines_total": n}
    if n and q["valid"] + q["expiring"] == 0: out["flags"].append("No line is backed by a valid, third-party verified EPD; results are indicative")
    return out
