"""Assessment report and evidence-gap analysis for one application, with PDF and Excel renderers.

Evidence state per credit (worst problem wins for the gap list, best state shown):
  none        no evidence file is mapped to the credit
  pending     files exist but none is accepted yet (Uploaded / Clarification required)
  rejected    every non-superseded file was rejected
  expired     accepted or uploaded files exist but all are past their expiry date
  accepted    at least one current, accepted file
"""
import datetime as dt, io
from .models import Assessment, Credit, Evidence, FrameworkVersion, Framework, Building, Application, Observation, User, Org, Certificate
from .scoring import score

OPEN_OBS = ("Open", "Reopened", "Responded")
SEV_ORDER = {"blocking": 0, "warning": 1, "info": 2}


def _ev_status(e, today):
    return "Expired" if e.expires_on and today.isoformat() > e.expires_on and e.status != "Superseded" else e.status


def build(s, a, today=None):
    today = today or dt.date.today()
    v = s.get(FrameworkVersion, a.version_id); fw = s.get(Framework, v.framework_id); b = s.get(Building, a.building_id)
    org = s.get(Org, b.org_id); asr = s.get(User, a.assessor_id) if a.assessor_id else None
    evs = s.query(Evidence).filter_by(application_id=a.id).order_by(Evidence.id).all()
    obs = s.query(Observation).filter_by(application_id=a.id).order_by(Observation.id).all()
    by_credit = {}
    for e in evs:
        for cid in (e.credit_ids or []): by_credit.setdefault(cid, []).append(e)
    open_by_credit = {}
    for o in obs:
        if o.status in OPEN_OBS and o.credit_id: open_by_credit.setdefault(o.credit_id, []).append(o)
    asm = {x.credit_id: x for x in a.assessments}
    rows, gaps = [], []
    def gap(code, sev, kind, msg): gaps.append({"credit": code, "severity": sev, "type": kind, "message": msg})
    for c in v.credits:
        x = asm.get(c.id); claimed = (x.claimed_points if x else 0) or 0
        active = (claimed > 0 or c.mandatory) and not (x and x.decision == "Not applicable")
        ev = [e for e in by_credit.get(c.id, []) if e.status != "Superseded"]
        st = [_ev_status(e, today) for e in ev]
        if not ev: state = "none"
        elif "Accepted" in st: state = "accepted"
        elif all(t == "Rejected" for t in st): state = "rejected"
        elif all(t == "Expired" for t in st): state = "expired"
        else: state = "pending"
        if active:
            if state == "none": gap(c.code, "blocking", "no_evidence", "No evidence is mapped to this credit.")
            elif state == "rejected": gap(c.code, "blocking", "evidence_rejected", "All evidence for this credit was rejected; upload a corrected file.")
            elif state == "expired": gap(c.code, "blocking", "evidence_expired", "All evidence for this credit has expired; upload a current version.")
            elif state == "pending": gap(c.code, "warning", "evidence_unverified", "Evidence has not been accepted by the assessor yet.")
            if state == "accepted" and any(t == "Expired" for t in st): gap(c.code, "warning", "some_evidence_expired", "Some mapped evidence has expired.")
            if state == "accepted" and any(t == "Clarification required" for t in st): gap(c.code, "warning", "clarification_needed", "An evidence file needs clarification.")
            if x and x.decision == "Pending" and a.status in ("Under review", "Technical review", "Ready for approval", "Clarification requested"):
                gap(c.code, "warning", "no_decision", "The assessor has not decided this credit yet.")
            if c.mandatory and x and x.decision in ("Rejected", "Ineligible"): gap(c.code, "blocking", "prerequisite_failed", f"Prerequisite {x.decision.lower()}; no rating can be awarded.")
            if open_by_credit.get(c.id): gap(c.code, "warning", "open_observation", f"{len(open_by_credit[c.id])} open observation(s) on this credit.")
            if x and x.decision == "Accepted" and x.awarded_points is not None and x.awarded_points < claimed: gap(c.code, "info", "points_reduced", f"Awarded {x.awarded_points:g} of {claimed:g} claimed points.")
            if ev and all(e.basis == "design_estimate" for e in ev) and a.status not in ("Draft",): gap(c.code, "info", "design_basis_only", "Evidence is a design estimate only; no measured or calculated basis.")
        rows.append({"code": c.code, "category": c.category, "name": c.name, "mandatory": bool(c.mandatory), "max": c.max_points, "claimed": claimed,
                     "path": x.path if x else None, "awarded": x.awarded_points if x else None, "decision": x.decision if x else None, "comment": x.comment if x else None, "evidence_state": state if active else ("n/a" if not ev else state),
                     "claimed_or_required": active, "evidence": [{"id": e.id, "title": e.title, "folder": e.folder, "status": _ev_status(e, today), "basis": e.basis, "expires_on": e.expires_on, "versions": len(e.versions)} for e in ev]})
    gaps.sort(key=lambda g: (SEV_ORDER[g["severity"]], g["credit"], g["type"]))
    ind = score(v.credits, a.assessments, v.levels, final=False, rules=v.rules); fin = score(v.credits, a.assessments, v.levels, final=True, rules=v.rules)
    levels = sorted(v.levels, key=lambda l: l["min_points"])
    def nxt(res):
        total = res.get("percentile", res["total_points"])         # percentile systems (GRIHA) compare the percentile, not raw points
        for lv in levels:
            if lv["min_points"] > total: return {"name": lv["name"], "points_needed": round(lv["min_points"] - total, 2), "unit": lv.get("unit", "points")}
        return None
    active_rows = [r for r in rows if r["claimed_or_required"]]
    by_state = {}
    for r in active_rows: by_state[r["evidence_state"]] = by_state.get(r["evidence_state"], 0) + 1
    folders = {}
    for e in evs:
        if e.status != "Superseded": folders[e.folder] = folders.get(e.folder, 0) + 1
    cert = s.query(Certificate).filter_by(application_id=a.id).first()
    n_block = sum(1 for g in gaps if g["severity"] == "blocking")
    return {"application": {"id": a.id, "status": a.status, "created": str(a.created)[:10], "assessor": asr.email if asr else None, "recertification_of": a.previous_cert_number},
            "building": {"code": b.code, "name": b.name, "city": b.city, "category": b.category, "area": b.built_up_area, "stage": b.stage, "organisation": org.name if org else None},
            "framework": {"name": fw.name, "code": fw.code, "version": v.version}, "as_of": today.isoformat(),
            "score": {"indicative": ind, "awarded": fin, "next_level_indicative": nxt(ind), "next_level_awarded": nxt(fin),
                      "max_points": sum(c.max_points for c in v.credits if not c.mandatory)},
            "certificate": {"number": cert.number, "rating": cert.rating, "status": cert.status_on(today), "valid_until": cert.valid_until} if cert else None,
            "credits": rows, "gaps": gaps,
            "summary": {"credits_claimed_or_required": len(active_rows), "evidence_by_state": by_state, "gaps_blocking": n_block,
                        "gaps_warning": sum(1 for g in gaps if g["severity"] == "warning"), "gaps_info": sum(1 for g in gaps if g["severity"] == "info"),
                        "ready_to_submit": n_block == 0, "evidence_files": sum(folders.values()), "evidence_by_folder": folders,
                        "observations_open": sum(1 for o in obs if o.status in OPEN_OBS), "observations_total": len(obs)},
            "observations": [{"id": o.id, "credit": next((c.code for c in v.credits if c.id == o.credit_id), None), "issue": o.issue, "status": o.status, "due": o.due} for o in obs]}


def gaps_only(d):
    return {"application": d["application"], "as_of": d["as_of"], "ready_to_submit": d["summary"]["ready_to_submit"], "summary": d["summary"], "gaps": d["gaps"]}


def to_xlsx(d):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook(); ws = wb.active; ws.title = "Summary"
    ws.append([f"Assessment report: {d['building']['name']}"]); ws["A1"].font = Font(bold=True, size=14)
    for k, v in (("Application", d["application"]["id"]), ("Status", d["application"]["status"]), ("Framework", f"{d['framework']['name']} v{d['framework']['version']}"),
                 ("Organisation", d["building"]["organisation"]), ("Assessor", d["application"]["assessor"]), ("As of", d["as_of"]),
                 ("Indicative points", d["score"]["indicative"]["total_points"]), ("Indicative rating", d["score"]["indicative"]["rating"]),
                 ("Awarded points", d["score"]["awarded"]["total_points"]), ("Awarded rating", d["score"]["awarded"]["rating"]),
                 ("Blocking gaps", d["summary"]["gaps_blocking"]), ("Warnings", d["summary"]["gaps_warning"]), ("Ready to submit", "yes" if d["summary"]["ready_to_submit"] else "no")):
        ws.append([k, v])
    ws.column_dimensions["A"].width = 24; ws.column_dimensions["B"].width = 40
    def sheet(name, head, data, widths):
        w = wb.create_sheet(name); w.append(head)
        for c in w[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F6E4A")
        for r in data: w.append(r)
        for i, wd in enumerate(widths): w.column_dimensions[chr(65 + i)].width = wd
        w.freeze_panes = "A2"; return w
    sheet("Credits", ["Code", "Category", "Credit", "Mandatory", "Max", "Claimed", "Awarded", "Decision", "Evidence", "Assessor comment"],
          [[r["code"], r["category"], r["name"], "yes" if r["mandatory"] else "", r["max"], r["claimed"], r["awarded"], r["decision"], r["evidence_state"], r["comment"]] for r in d["credits"]], (10, 16, 36, 10, 8, 9, 9, 12, 12, 40))
    w = sheet("Evidence gaps", ["Severity", "Credit", "Type", "Detail"], [[g["severity"], g["credit"], g["type"], g["message"]] for g in d["gaps"]], (10, 10, 22, 70))
    red = PatternFill("solid", fgColor="F8D7DA"); amb = PatternFill("solid", fgColor="FFF3CD")
    for row in w.iter_rows(min_row=2):
        if row[0].value == "blocking": row[0].fill = red
        elif row[0].value == "warning": row[0].fill = amb
    sheet("Evidence files", ["Credit", "File", "Folder", "Status", "Basis", "Expires", "Versions"],
          [[r["code"], e["title"], e["folder"], e["status"], e["basis"], e["expires_on"], e["versions"]] for r in d["credits"] for e in r["evidence"]], (10, 36, 18, 22, 16, 12, 9))
    sheet("Observations", ["#", "Credit", "Status", "Due", "Issue"], [[o["id"], o["credit"], o["status"], o["due"], o["issue"]] for o in d["observations"]], (6, 10, 12, 12, 80))
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def to_pdf(d):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    st = getSampleStyleSheet(); buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28, title=f"Assessment report #{d['application']['id']}", author="Green Building Certification Platform")
    green = colors.HexColor("#1F6E4A")
    P = lambda x, s="BodyText": Paragraph(str(x if x is not None else "–").replace("&", "&amp;").replace("<", "&lt;"), st[s])
    def table(data, widths=None, shade=None):
        t = Table(data, colWidths=widths, repeatRows=1)
        sty = [("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]
        for i, c in (shade or {}).items(): sty.append(("BACKGROUND", (0, i), (0, i), c))
        t.setStyle(TableStyle(sty)); return t
    A, B, F, S, M = d["application"], d["building"], d["framework"], d["score"], d["summary"]
    el = [P("Assessment report", "Title"), P(f"{B['name']} ({B['code']}) · {B['city'] or ''} · {B['organisation']}"),
          P(f"Application #{A['id']} · {A['status']} · {F['name']} v{F['version']} · assessor {A['assessor'] or 'not assigned'} · as of {d['as_of']}"), Spacer(1, 8)]
    ind, fin = S["indicative"], S["awarded"]
    el.append(table([["", "Points", "Rating", "Prerequisites"], ["Claimed (indicative)", ind["total_points"], ind["rating"] or "–", "met" if ind["prerequisites_met"] else "NOT met"],
                     ["Awarded (assessor)", fin["total_points"], fin["rating"] or "–", "met" if fin["prerequisites_met"] else "NOT met"]], [130, 70, 120, 100]))
    nl = S["next_level_awarded"] if A["status"] != "Draft" else S["next_level_indicative"]
    if nl: el += [Spacer(1, 4), P(f"{nl['points_needed']:g} more points needed for {nl['name']}.")]
    el += [Spacer(1, 8), P("Evidence readiness", "Heading3"),
           P(f"{M['credits_claimed_or_required']} credits claimed or required · evidence: " + (", ".join(f"{k} {v}" for k, v in M["evidence_by_state"].items()) or "–") +
             f" · {M['gaps_blocking']} blocking gap(s), {M['gaps_warning']} warning(s) · " + ("ready to submit" if M["ready_to_submit"] else "NOT ready to submit"))]
    el += [Spacer(1, 6), P("Evidence gaps", "Heading3")]
    sev = {"blocking": colors.HexColor("#F8D7DA"), "warning": colors.HexColor("#FFF3CD"), "info": colors.HexColor("#E7F1FF")}
    if d["gaps"]:
        rows = [["Severity", "Credit", "Detail"]] + [[g["severity"], g["credit"], P(g["message"])] for g in d["gaps"]]
        el.append(table(rows, [60, 60, 420], {i + 1: sev[g["severity"]] for i, g in enumerate(d["gaps"])}))
    else: el.append(P("No gaps found."))
    el += [Spacer(1, 8), P("Credits", "Heading3")]
    rows = [["Code", "Credit", "Max", "Claimed", "Awarded", "Decision", "Evidence"]] + [[r["code"], P(r["name"]), r["max"], r["claimed"], "–" if r["awarded"] is None else r["awarded"], r["decision"], r["evidence_state"]] for r in d["credits"]]
    el.append(table(rows, [50, 200, 35, 45, 45, 70, 60]))
    if d["observations"]:
        el += [Spacer(1, 8), P("Observations", "Heading3"), table([["#", "Credit", "Status", "Issue"]] + [[o["id"], o["credit"] or "–", o["status"], P(o["issue"])] for o in d["observations"]], [25, 55, 70, 390])]
    doc.build(el); return buf.getvalue()
