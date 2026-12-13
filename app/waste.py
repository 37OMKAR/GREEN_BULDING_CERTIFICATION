"""Waste register: consignments by stream and destination, diversion rate, hauler records."""
import csv, io
from .calculators import waste_diversion, CalcError

PHASES = ("construction", "demolition", "operation")
STREAMS = {"concrete_masonry": "Concrete and masonry", "metals": "Metals", "wood": "Wood", "plastics": "Plastics", "paper_cardboard": "Paper and cardboard",
           "glass": "Glass", "gypsum": "Gypsum and plasterboard", "organic": "Organic / food / garden", "soil_excavation": "Excavated soil",
           "e_waste": "Electronic waste", "hazardous": "Hazardous waste", "mixed": "Mixed / other"}
HAZARDOUS = ("hazardous", "e_waste")
DIVERTED = ("reused", "recycled", "recovered")           # recovered = composting, energy recovery
DISPOSED = ("landfill", "incineration", "hazardous_treatment")
DESTINATIONS = DIVERTED + DISPOSED


def validate(e):
    if e["phase"] not in PHASES: raise ValueError(f"phase must be one of {PHASES}")
    if e["stream"] not in STREAMS: raise ValueError(f"stream must be one of {sorted(STREAMS)}")
    if e["destination"] not in DESTINATIONS: raise ValueError(f"destination must be one of {DESTINATIONS}")
    if not (e["kg"] and e["kg"] > 0): raise ValueError("kg must be greater than zero")
    if e["stream"] in HAZARDOUS:
        if not (e.get("ticket_ref") or "").strip(): raise ValueError("hazardous and electronic waste need a manifest / ticket reference")
        if e["destination"] in ("landfill", "incineration"): raise ValueError("hazardous and electronic waste must go to recycling, recovery or hazardous treatment, not landfill or plain incineration")


def summary(rows, area_m2=None, target_pct=None):
    rows = [r for r in rows if not r.voided]
    total = sum(r.kg for r in rows); by = lambda f: {}
    def tally(key):
        d = {}
        for r in rows:
            x = d.setdefault(key(r) or "unspecified", {"kg": 0.0, "diverted_kg": 0.0}); x["kg"] += r.kg
            if r.destination in DIVERTED: x["diverted_kg"] += r.kg
        for x in d.values(): x["kg"] = round(x["kg"], 1); x["diverted_kg"] = round(x["diverted_kg"], 1); x["diversion_pct"] = round(100 * x["diverted_kg"] / x["kg"], 1) if x["kg"] else None
        return d
    by_dest = {}
    for r in rows: by_dest[r.destination] = round(by_dest.get(r.destination, 0) + r.kg, 1)
    s = {"entries": len(rows), "total_kg": round(total, 1), "by_stream": tally(lambda r: r.stream), "by_destination": by_dest, "by_hauler": tally(lambda r: r.hauler),
         "by_month": dict(sorted(tally(lambda r: r.date[:7]).items())), "by_phase": tally(lambda r: r.phase), "indicator": None, "flags": [], "notes": []}
    if total > 0:
        k = lambda d: sum(r.kg for r in rows if r.destination == d)
        try: v, u, m = waste_diversion(k("reused"), k("recycled"), k("recovered"), total); s["indicator"] = {"value": round(v, 1), "unit": u, "method": m}
        except CalcError as e: s["flags"].append(str(e))
        s["hazardous_kg"] = round(sum(r.kg for r in rows if r.stream in HAZARDOUS), 1)
        if area_m2: s["intensity_kg_per_m2"] = round(total / area_m2, 2)
        no_t = sum(1 for r in rows if not (r.ticket_ref or "").strip()); no_h = sum(1 for r in rows if not (r.hauler or "").strip())
        if no_t: s["flags"].append(f"{no_t} consignment(s) have no ticket / weighbridge reference")
        if no_h: s["flags"].append(f"{no_h} consignment(s) have no hauler recorded")
        if s["indicator"] and target_pct is not None and s["indicator"]["value"] < target_pct: s["flags"].append(f"Diversion {s['indicator']['value']}% is below the {target_pct:g}% target")
        strict = k("reused") + k("recycled")
        s["strict_diversion_pct"] = round(100 * strict / total, 1); s["ticket_coverage_pct"] = round(100 * (len(rows) - no_t) / len(rows), 1)
        if k("recovered") > 0: s["notes"].append(f"{100 * k('recovered') / total:.0f}% of the waste goes to 'recovered' (composting or energy recovery) and counts as diverted; reuse and recycling alone give {s['strict_diversion_pct']}%")
        mixed = sum(r.kg for r in rows if r.stream == "mixed")
        if mixed > 0.3 * total: s["notes"].append(f"{100 * mixed / total:.0f}% of the waste is recorded as mixed; segregating it raises the diversion rate and the quality of the record")
    return s


def to_csv(rows):
    b = io.StringIO(); w = csv.writer(b); w.writerow(["id", "date", "phase", "stream", "destination", "kg", "hauler", "facility", "ticket_ref", "note", "voided", "void_reason", "entered_by"])
    for r in rows: w.writerow([r.id, r.date, r.phase, r.stream, r.destination, r.kg, r.hauler, r.facility, r.ticket_ref, r.note, int(r.voided), r.void_reason, r.entered_by])
    return b.getvalue()
