"""Portfolio dashboard data + PDF / Excel renderers (owner and authority reporting)."""
import datetime as dt, io
from .models import (Building, Application, Certificate, CalcResult, Evidence, Observation, NonConformance, Org,
                     FrameworkVersion, Framework)

KEY_INDICATORS = ["eui", "water_intensity", "renewable_share", "waste_diversion", "operational_carbon", "embodied_carbon"]
EXPIRY_WARN_DAYS = 90


def _eff(c, today):
    if c.status == "Active" and c.valid_until and today.isoformat() > c.valid_until: return "Expired"
    return c.status


def build(s, org_id=None, today=None, extra_building_ids=None):
    today = today or dt.date.today()
    bq = s.query(Building).order_by(Building.id)
    if extra_building_ids is not None:     # applicant-side view: own organisation plus buildings the user was added to
        from sqlalchemy import or_
        bq = bq.filter(or_(Building.org_id == org_id, Building.id.in_(extra_building_ids or [-1])))
    elif org_id: bq = bq.filter(Building.org_id == org_id)
    buildings = bq.all(); ids = [b.id for b in buildings]
    apps = s.query(Application).filter(Application.building_id.in_(ids)).order_by(Application.id).all() if ids else []
    by_b = {}
    for a in apps: by_b.setdefault(a.building_id, []).append(a)
    app_ids = [a.id for a in apps]
    certs = s.query(Certificate).filter(Certificate.application_id.in_(app_ids)).order_by(Certificate.id).all() if app_ids else []
    cert_by_app = {}
    for c in certs: cert_by_app.setdefault(c.application_id, []).append(c)
    calc = {}
    if ids:
        for r in s.query(CalcResult).filter(CalcResult.building_id.in_(ids)).order_by(CalcResult.id): 
            if r.value is not None: calc[(r.building_id, r.indicator)] = r   # latest wins
    open_obs = {}
    if app_ids:
        for o in s.query(Observation).filter(Observation.application_id.in_(app_ids), Observation.status.in_(["Open", "Reopened", "Responded"])): open_obs[o.application_id] = open_obs.get(o.application_id, 0) + 1
    exp_ev = {}
    if app_ids:
        for e in s.query(Evidence).filter(Evidence.application_id.in_(app_ids)):
            if e.expires_on and e.status != "Superseded" and today.isoformat() > e.expires_on: exp_ev[e.application_id] = exp_ev.get(e.application_id, 0) + 1
    open_nc = {}
    if ids:
        for n in s.query(NonConformance).filter(NonConformance.building_id.in_(ids), NonConformance.status != "Verified closed"): open_nc[n.building_id] = open_nc.get(n.building_id, 0) + 1
    ver = {}
    def fwname(vid):
        if vid not in ver:
            v = s.get(FrameworkVersion, vid); ver[vid] = f"{s.get(Framework, v.framework_id).name} v{v.version}" if v else ""
        return ver[vid]

    rows = []; by_stage = {}; by_cat = {}; area = 0.0; ratings = {}; cert_status = {}; expiring = []; app_status = {}
    for b in buildings:
        by_stage[b.stage] = by_stage.get(b.stage, 0) + 1; by_cat[b.category] = by_cat.get(b.category, 0) + 1; area += b.built_up_area or 0
        ba = by_b.get(b.id, []); last = ba[-1] if ba else None
        bc = [(c, a) for a in ba for c in cert_by_app.get(a.id, [])]
        cur = None
        for c, a in bc:                      # best current certificate: an Active one wins, else the latest
            if cur is None or (_eff(c, today) == "Active" and _eff(cur[0], today) != "Active") or (_eff(c, today) == _eff(cur[0], today) and c.id > cur[0].id): cur = (c, a)
        for a in ba: app_status[a.status] = app_status.get(a.status, 0) + 1
        for c, a in bc:
            st = _eff(c, today); cert_status[st] = cert_status.get(st, 0) + 1
            if st == "Active":
                ratings[c.rating] = ratings.get(c.rating, 0) + 1
                if c.valid_until:
                    days = (dt.date.fromisoformat(c.valid_until) - today).days
                    if days <= EXPIRY_WARN_DAYS: expiring.append(dict(number=c.number, building=b.name, valid_until=c.valid_until, days_left=days))
        ind = {k: (round(calc[(b.id, k)].value, 2), calc[(b.id, k)].unit, calc[(b.id, k)].basis) for k in KEY_INDICATORS if (b.id, k) in calc}
        rows.append(dict(id=b.id, code=b.code, name=b.name, category=b.category, stage=b.stage, area=b.built_up_area, city=b.city,
                         application=(dict(id=last.id, status=last.status, framework=fwname(last.version_id)) if last else None),
                         certificate=(dict(number=cur[0].number, rating=cur[0].rating, status=_eff(cur[0], today), valid_until=cur[0].valid_until) if cur else None),
                         indicators=ind, open_observations=sum(open_obs.get(a.id, 0) for a in ba), expired_evidence=sum(exp_ev.get(a.id, 0) for a in ba),
                         open_non_conformances=open_nc.get(b.id, 0)))
    eui = [r["indicators"]["eui"][0] for r in rows if "eui" in r["indicators"]]
    expiring.sort(key=lambda x: x["days_left"])
    org = s.get(Org, org_id).name if org_id and s.get(Org, org_id) else "All organisations"
    return dict(scope=org, as_of=today.isoformat(),
                totals=dict(buildings=len(rows), built_up_area=round(area, 1), certified_active=sum(ratings.values()),
                            avg_eui=round(sum(eui) / len(eui), 1) if eui else None, open_observations=sum(r["open_observations"] for r in rows),
                            open_non_conformances=sum(r["open_non_conformances"] for r in rows), expired_evidence=sum(r["expired_evidence"] for r in rows)),
                by_stage=by_stage, by_category=by_cat, ratings=ratings, certificate_status=cert_status, application_status=app_status,
                expiring=expiring, buildings=rows)


def _ind(r, k):
    v = r["indicators"].get(k); return f"{v[0]} {v[1]}" if v else ""


def to_xlsx(d):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "Summary"
    ws.append(["Portfolio report"]); ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Scope", d["scope"]]); ws.append(["As of", d["as_of"]]); ws.append([])
    for k, v in d["totals"].items(): ws.append([k.replace("_", " ").capitalize(), v])
    for title, m in (("Buildings by stage", d["by_stage"]), ("Buildings by category", d["by_category"]), ("Active certificates by rating", d["ratings"]),
                     ("Certificates by status", d["certificate_status"]), ("Applications by status", d["application_status"])):
        ws.append([]); ws.append([title]); ws.cell(ws.max_row, 1).font = Font(bold=True)
        for k, v in m.items(): ws.append([k, v])
    ws.column_dimensions["A"].width = 34
    b = wb.create_sheet("Buildings"); head = ["Code", "Name", "City", "Category", "Stage", "Area m2", "Application", "Certificate", "Rating", "Cert status", "Valid until"] + KEY_INDICATORS + ["Open observations", "Expired evidence", "Open NCs"]
    b.append(head)
    for c in b[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F6E4A")
    for r in d["buildings"]:
        a = r["application"] or {}; c = r["certificate"] or {}
        b.append([r["code"], r["name"], r["city"], r["category"], r["stage"], r["area"], a.get("status"), c.get("number"), c.get("rating"), c.get("status"), c.get("valid_until")]
                 + [(r["indicators"].get(k) or [None])[0] for k in KEY_INDICATORS] + [r["open_observations"], r["expired_evidence"], r["open_non_conformances"]])
    for col, w in zip("ABCDEFGHIJK", (12, 28, 14, 14, 14, 10, 22, 18, 12, 12, 12)): b.column_dimensions[col].width = w
    b.freeze_panes = "C2"
    e = wb.create_sheet("Expiring certificates"); e.append(["Certificate", "Building", "Valid until", "Days left"])
    for x in d["expiring"]: e.append([x["number"], x["building"], x["valid_until"], x["days_left"]])
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def to_pdf(d):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    st = getSampleStyleSheet(); buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24, title="Portfolio report", author="Green Building Certification Platform")
    green = colors.HexColor("#1F6E4A")
    def table(data, widths=None):
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F6F3")]), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t
    P = lambda x, s="BodyText": Paragraph(str(x).replace("&", "&amp;").replace("<", "&lt;"), st[s])
    el = [P("Portfolio report", "Title"), P(f"{d['scope']} · as of {d['as_of']}"), Spacer(1, 8)]
    T = d["totals"]
    el.append(table([["Buildings", "Built-up area m²", "Active certificates", "Average EUI", "Open observations", "Open non-conformances", "Expired evidence"],
                     [T["buildings"], T["built_up_area"], T["certified_active"], T["avg_eui"] if T["avg_eui"] is not None else "–", T["open_observations"], T["open_non_conformances"], T["expired_evidence"]]]))
    el.append(Spacer(1, 8))
    def kv(title, m): return [[title, ""]] + ([[k, v] for k, v in m.items()] or [["–", ""]])
    el.append(Table([[table(kv("By stage", d["by_stage"])), table(kv("Active ratings", d["ratings"])), table(kv("Certificate status", d["certificate_status"])), table(kv("Application status", d["application_status"]))]]))
    el.append(Spacer(1, 10)); el.append(P("Certificates expiring within 90 days or already expired", "Heading3"))
    el.append(table([["Certificate", "Building", "Valid until", "Days left"]] + [[x["number"], x["building"], x["valid_until"], x["days_left"]] for x in d["expiring"]]) if d["expiring"] else P("None."))
    el.append(Spacer(1, 10)); el.append(P("Buildings", "Heading3"))
    rows = [["Code", "Building", "Stage", "Application", "Certificate", "EUI", "Water", "Carbon (op.)", "Obs.", "Exp. ev.", "NCs"]]
    for r in d["buildings"]:
        c = r["certificate"]; a = r["application"]
        rows.append([P(r["code"]), P(r["name"]), r["stage"], P(a["status"] if a else "–"), P(f"{c['rating']} ({c['status']})" if c else "–"),
                     _ind(r, "eui"), _ind(r, "water_intensity"), _ind(r, "operational_carbon"), r["open_observations"], r["expired_evidence"], r["open_non_conformances"]])
    el.append(table(rows, [60, 130, 60, 90, 100, 70, 70, 80, 30, 40, 30]))
    doc.build(el); return buf.getvalue()
