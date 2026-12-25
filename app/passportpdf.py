"""Printable Digital Building Passport. It prints what is recorded for one building; anything not recorded is printed as not recorded.
It is a summary, not a certificate: certificates are issued and verified separately."""
from __future__ import annotations
import datetime as dt, io
from xml.sax.saxutils import escape

NOT = "Not recorded"
HAZARDS = ["flood", "heat", "cyclone", "coastal", "landslide", "water_stress", "air_quality", "biodiversity"]
NAMES = {"eui": "Energy use intensity", "water_intensity": "Water use intensity", "renewable_share": "Renewable share", "waste_diversion": "Waste diverted",
         "operational_carbon": "Operational carbon", "embodied_carbon": "Embodied carbon", "energy_savings": "Energy savings",
         "built_up": "Built-up", "trees_and_grass": "Trees and grass", "crops_and_fallow": "Crops and fallow", "water_and_wetland": "Water and wetland",
         "barren_and_waste": "Barren and waste", "snow": "Snow", "other": "Other"}


def label(k): return NAMES.get(k, str(k).replace("_", " ").capitalize())
def val(v): return NOT if v is None or v == "" else str(v)
def year(y): return str(y or "").replace("_", "-")


def sections(p, hazard_levels):
    """[(title, rows, note)] from the passport answer. Separate from drawing so the content can be tested."""
    loc = p["location"]; perf = p["performance"] if isinstance(p["performance"], dict) else {}; land = p.get("land_cover")
    place = ", ".join(x for x in (loc.get("city"), loc.get("state"), loc.get("country")) if x)
    out = [("Building", [["Code", p["building_id"]], ["Name", p["name"]], ["Category", val(p["category"])], ["Stage", val(p["stage"])],
                         ["Built-up area", f"{p['area']:,.0f} m²" if p.get("area") else NOT], ["Profile completeness", f"{p['profile_completeness']}%"]], None),
           ("Location", [["Place", val(place)], ["Coordinates", f"{loc['lat']:.5f}, {loc['lon']:.5f}" if loc.get("lat") is not None and loc.get("lon") is not None else NOT],
                         ["Climate zone", val(loc.get("climate_zone"))], ["Site area", f"{p['site_area_m2']:,.0f} m² (from the site boundary)" if p.get("site_area_m2") else NOT]], None)]
    certs = [[c["number"], val(c["rating"]), c["status"], val(c["valid_until"])] for c in p["certification_history"]]
    out.append(("Certification", [["Certificate", "Rating", "Status", "Valid until"]] + certs if certs else [["Certificates", "None issued on this platform"]],
                "Verify a certificate with its number on the platform; this page is not proof of certification."))
    keys = ["eui", "water_intensity", "renewable_share", "waste_diversion", "operational_carbon", "embodied_carbon"]
    keys += [k for k in sorted(perf) if k not in keys]
    out.append(("Performance and carbon", [["Indicator", "Value", "Basis", "Period"]] + [
        [label(k), f"{perf[k]['value']:,.2f} {perf[k]['unit']}", val(perf[k]["basis"]).replace("_", " "), val(perf[k]["period"]).replace("..", " to ")] if k in perf else [label(k), NOT, "", ""] for k in keys], None))
    out.append(("Climate hazards", [["Hazard", "Highest recorded level"]] + [[label(h), hazard_levels[h].replace("_", " ") if h in hazard_levels else "Not assessed"] for h in HAZARDS],
                "Screening only. Not assessed does not mean low risk."))
    if land and land.get("latest"):
        where = "Inside the site boundary" if not land.get("radius_m") else f"Within {land['radius_m']} m of the building"
        rows = [["Cover", "Share"]] + [[label(k), f"{v}%"] for k, v in land["latest"]["shares"].items() if v > 0]
        note = f"{where}{', ' + year(land['latest']['year']) if land['latest'].get('year') else ''}. Source: Bhuvan, NRSC/ISRO; terms of use not verified. Coarse mapping of the surroundings, not the plot."
        out.append(("Surrounding land cover", rows, note))
    else:
        out.append(("Surrounding land cover", [["Land cover", NOT]], None))
    out.append(("Open items", [["Open non-conformances", str(p["open_non_conformances"])], ["Missing profile fields", ", ".join(label(f) for f in p["missing_fields"]) or "None"]], None))
    return out


def build(p, hazard_levels, today=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    st = getSampleStyleSheet(); buf = io.BytesIO(); green = colors.HexColor("#1F6E4A")
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36, title=f"Digital Building Passport {p['building_id']}", author="Green Building Certification Platform")
    P = lambda x, s="BodyText": Paragraph(escape(str(x)), st[s])
    el = [P("Digital Building Passport", "Title"), P(f"{p['name']} ({p['building_id']}) · printed {(today or dt.date.today()).isoformat()}")]
    for title, rows, note in sections(p, hazard_levels):
        n = len(rows[0]); w = doc.width
        widths = [w * 0.34, w * 0.66] if n == 2 else [w * 0.32, w * 0.27, w * 0.17, w * 0.24]
        t = Table([[P(c) for c in r] for r in rows], colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D6CF")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#F1F6F3")]), ("LINEABOVE", (0, 0), (-1, 0), 1.2, green)]))
        el += [Spacer(1, 6), P(title, "Heading3"), t]
        if note: el.append(P(note, "Italic"))
    doc.build(el); return buf.getvalue()
