"""Certification planning for one application: a credit work plan, a target-rating gap view and a document checklist.

The work plan is the only thing stored here: who takes care of each credit, by when, and how far it is. The gap view and the
checklist only read the application, its evidence and the framework version. Nothing here claims or awards points, changes an
application's status or issues anything, and no requirement is made up: what evidence a credit needs is shown only where the
framework version records it.

Access follows the application (get_app: own organisation or project team, or the assigned assessor and reviewer). The work plan is
the applicant side's internal planning, so assessors, reviewers, authorities and regulators do not see it; row-level security agrees.
Who may plan: an administrator, the owning organisation's owners and consultants, and project-team owners and consultants with
contribute or manage access. Outside the owning organisation, only a project manager can pick the organisation's own staff. The
person a credit is assigned to may update its status and note.
"""
import datetime as dt, io, math, re, types

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError

from . import appreports as AR
from .finite import StrictModel as BaseModel
from .models import Application, Building, CreditTask, Evidence, FrameworkVersion, ProjectMember, User, now
from .scoring import NA, cap_for, score

STATUSES = ("not_started", "in_progress", "blocked", "done")
READERS = ("owner", "consultant", "contractor", "facility_manager", "investor", "admin")   # who may see a work plan
PLANNERS = ("owner", "consultant", "admin")                                                 # who may manage one
ASSIGNABLE = ("owner", "consultant", "contractor", "facility_manager")                      # who a credit can be given to
CLAIMING_OPEN = ("Draft", "Clarification requested")
NOTE_MAX, BULK_MAX = 500, 200
EVIDENCE_WORDS = {"none": "No document", "pending": "Uploaded, not yet accepted", "accepted": "Accepted", "rejected": "Rejected", "expired": "Expired", "n/a": "-"}


class TaskIn(BaseModel):
    assignee_id: int | None = None
    due: str | None = None
    status: str | None = None
    note: str | None = None


class BulkTaskIn(TaskIn):
    credit_ids: list[int]


# ---------------------------------------------------------------- people and permissions
def assignable_people(s, b):
    """{user id: (user, 'organisation' | 'team')}: the active people who can be given work on this building. Call as the system."""
    people = {x.id: (x, "organisation") for x in s.query(User).filter(User.org_id == b.org_id, User.role.in_(ASSIGNABLE), User.is_active == True)}
    writers = [m.user_id for m in s.query(ProjectMember).filter_by(building_id=b.id) if m.access in ("contribute", "manage")]
    if writers:
        for x in s.query(User).filter(User.id.in_(writers), User.role.in_(ASSIGNABLE), User.is_active == True): people.setdefault(x.id, (x, "team"))
    return people


def plan_level(u, b, membership):
    """'all': manages the plan and may pick anyone eligible. 'team': manages it but picks only the project team. None: does not manage it."""
    if u.role == "admin": return "all"
    if u.role not in PLANNERS: return None
    if u.org_id == b.org_id: return "all"
    if not membership or membership.access == "view": return None
    return "all" if membership.access == "manage" else "team"


def pickable(level, people):
    if level == "all": return people
    return {uid: p for uid, p in people.items() if p[1] == "team"} if level == "team" else {}


# ---------------------------------------------------------------- work plan
def overdue(t, today): return bool(t and t.due and t.status != "done" and t.due < today.isoformat())


def task_view(t, people, today, closed=False):
    who = people.get(t.assignee_id)
    return {"assignee_id": t.assignee_id, "assignee": who[0].email if who else None, "due": t.due, "status": t.status, "note": t.note or "",
            "overdue": overdue(t, today) and not closed, "updated_by": t.updated_by, "updated": str(t.updated) if t.updated else None}


def summarise(rows):
    live = [r for r in rows if r["applies"]]
    by_status = {k: 0 for k in STATUSES}; by_person = {}
    for r in live:
        t = r["task"]; st = t["status"] if t else "not_started"; by_status[st] += 1
        key = t["assignee_id"] if t else None
        p = by_person.setdefault(key, {"assignee_id": key, "assignee": t["assignee"] if t else None, "credits": 0, "done": 0, "overdue": 0})
        p["credits"] += 1; p["done"] += st == "done"; p["overdue"] += bool(t and t["overdue"])
    return {"credits": len(live), **by_status, "percent_done": round(100 * by_status["done"] / len(live)) if live else 0,
            "unassigned": sum(1 for r in live if not (r["task"] and r["task"]["assignee_id"])),
            "overdue": sum(1 for r in live if r["task"] and r["task"]["overdue"]),
            "done_without_document": [r["code"] for r in live if r["task"] and r["task"]["status"] == "done" and not r["documents"]],
            "by_assignee": sorted(by_person.values(), key=lambda p: (p["assignee_id"] is None, -p["overdue"], p["assignee"] or ""))}


def check_changes(changes, t, allowed, today):
    """The validated column values for a request to change one task (t is None when the credit has no plan yet)."""
    if not changes: raise HTTPException(422, "nothing to change")
    out = {}
    if "status" in changes:
        if changes["status"] not in STATUSES: raise HTTPException(422, f"status must be one of {', '.join(STATUSES)}")
        out["status"] = changes["status"]
    if "note" in changes:
        note = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", changes["note"] or "").strip()
        if len(note) > NOTE_MAX: raise HTTPException(422, f"a note is at most {NOTE_MAX} characters")
        out["note"] = note or None
    if "due" in changes:
        due = changes["due"] or None
        if due is not None:
            try: day = dt.date.fromisoformat(due) if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", due) else None
            except ValueError: day = None
            if day is None: raise HTTPException(422, "due must be a date as YYYY-MM-DD")
            if due != (t.due if t else None) and day < today: raise HTTPException(422, "the due date is in the past")
            if day.year > today.year + 10: raise HTTPException(422, "the due date is more than ten years ahead")
        out["due"] = due
    if "assignee_id" in changes:
        who = changes["assignee_id"]
        if who is not None and who != (t.assignee_id if t else None) and who not in allowed:
            raise HTTPException(422, "this person cannot be given work on this project; pick someone from the list")
        out["assignee_id"] = who
    return out


def overdue_notices(s, today, notify, terminal):
    """One notice per credit, due date and person: to whoever has the credit and whoever handed it out, otherwise to the owning
    organisation's owners and consultants. People who can no longer work on the building are not told anything."""
    created = 0
    for t in s.query(CreditTask).filter(CreditTask.status != "done", CreditTask.due.isnot(None), CreditTask.due < today.isoformat()).order_by(CreditTask.id):
        a = s.get(Application, t.application_id)
        if not a or a.status in terminal: continue
        c = next((c for c in s.get(FrameworkVersion, a.version_id).credits if c.code == t.credit_code), None)
        x = next((x for x in a.assessments if c and x.credit_id == c.id), None)
        if not x or x.decision == NA: continue
        b = s.get(Building, a.building_id); people = assignable_people(s, b)
        to = [uid for uid in dict.fromkeys((t.assignee_id, t.assigned_by)) if uid in people]
        if not to: to = [p.id for p, _ in people.values() if p.org_id == b.org_id and p.role in ("owner", "consultant")]
        who = people.get(t.assignee_id)
        for uid in to:
            whose = "assigned to you" if uid == t.assignee_id else f"assigned to {who[0].email}" if who else "not assigned to anyone"
            text = f"Overdue: credit {c.code} ({c.name}) on application #{a.id}, {b.name}, was due {t.due} and is {whose}."
            if notify(s, uid, "work_overdue", text, f"app:{a.id}", f"wpo:{t.id}:{t.due}:{uid}"): created += 1
    return created


# ---------------------------------------------------------------- target rating
def counted_points(x, cap):
    """What the current position can rely on: the award once a credit is accepted, nothing once it is refused, otherwise the claim."""
    if x is None: return 0.0
    if x.decision == "Accepted": return min(x.awarded_points or 0, cap)
    if x.decision in ("Rejected", "Ineligible"): return 0.0
    return min(x.claimed_points or 0, cap)


def position(v, asm, points):
    """The scoring engine applied to a set of points per credit id (a what-if: nothing is stored)."""
    trial = [types.SimpleNamespace(credit_id=c.id, claimed_points=points.get(c.id, 0), awarded_points=points.get(c.id, 0),
                                   decision=asm[c.id].decision if c.id in asm else "Pending", path=asm[c.id].path if c.id in asm else None) for c in v.credits]
    r = score(v.credits, trial, v.levels, final=False, rules=v.rules)
    return r.get("percentile", r["total_points"]), r["total_points"], r.get("applicable_points")


def target_view(a, v, report, level_name):
    """Points still needed for a rating, the prerequisites still open and the unclaimed credits that could supply the points."""
    levels = sorted(v.levels or [], key=lambda l: l["min_points"])
    if not levels: raise HTTPException(409, "this framework version has no rating levels")
    percent = all(l.get("unit") == "percent" for l in levels)
    asm = {x.credit_id: x for x in a.assessments}; state_of = {c.id: r["evidence_state"] for c, r in zip(v.credits, report["credits"])}
    live = [c for c in v.credits if not (c.id in asm and asm[c.id].decision == NA)]
    cap = {c.id: cap_for(c, asm.get(c.id)) for c in live}
    points = {c.id: counted_points(asm.get(c.id), cap[c.id]) for c in live if not c.mandatory}
    value, total, denom = position(v, asm, points)
    if level_name:
        target = next((l for l in levels if l["name"].lower() == level_name.strip().lower()), None)
        if not target: raise HTTPException(422, "level must be one of: " + ", ".join(l["name"] for l in levels))
    else:
        target = next((l for l in levels if l["min_points"] > value), levels[-1])
    goal = target["min_points"]; short = round(max(0.0, goal - value), 2)
    if not short: needed = 0.0
    elif percent: needed = math.ceil((goal * (denom or 0) / 100 - total) * 100 - 1e-6) / 100
    else: needed = short

    prerequisites = []
    for c in live:
        if not c.mandatory: continue
        x = asm.get(c.id)
        if x and x.decision == "Accepted": state = "accepted"
        elif x and x.decision in ("Rejected", "Ineligible"): state = "refused"
        elif c.paths and not (x and x.path): state = "choose_path"
        else: state = {"none": "no_document", "rejected": "document_rejected", "expired": "document_expired"}.get(state_of[c.id], "awaiting_assessment")
        prerequisites.append({"credit_id": c.id, "code": c.code, "name": c.name, "state": state})

    # credits the assessor has not decided yet (or refused) that still have points to give, readiest first
    open_credits = [c for c in live if not c.mandatory and not (c.id in asm and asm[c.id].decision == "Accepted") and cap[c.id] - points[c.id] > 0]
    ready = {"accepted": 0, "pending": 1, "rejected": 1, "expired": 1}
    open_credits.sort(key=lambda c: (ready.get(state_of[c.id], 2), -(cap[c.id] - points[c.id]), c.code))
    trial = dict(points); trial_value, trial_total = value, total; candidates = []
    for c in open_credits:
        alone = round(position(v, asm, {**points, c.id: cap[c.id]})[1] - total, 2)          # category limits included
        chosen = False
        if trial_value < goal:
            after_value, after_total, _ = position(v, asm, {**trial, c.id: cap[c.id]})
            if after_total > trial_total: chosen = True; trial[c.id] = cap[c.id]; trial_value, trial_total = after_value, after_total
        x = asm.get(c.id); notes = []
        if c.paths and not (x and x.path): notes.append("choose a compliance path")
        if x and x.decision in ("Rejected", "Ineligible"): notes.append("the assessor refused the earlier claim")
        if alone <= 0: notes.append("the category limit is already reached")
        candidates.append({"credit_id": c.id, "code": c.code, "name": c.name, "category": c.category, "claimed": (x.claimed_points if x else 0) or 0, "max": cap[c.id],
                           "available": round(cap[c.id] - points[c.id], 2), "adds": alone, "evidence_state": state_of[c.id], "suggested": chosen, "notes": notes})
    best_value, best_total, _ = position(v, asm, {**points, **{c.id: cap[c.id] for c in open_credits}})
    name_at = lambda val: next((l["name"] for l in reversed(levels) if val >= l["min_points"]), None)
    return {"levels": [{"name": l["name"], "min_points": l["min_points"]} for l in levels], "unit": "percent" if percent else "points",
            "target": {"name": target["name"], "min_points": goal},
            "current": {"value": value, "total_points": total, "level_on_points": name_at(value), **({"applicable_points": denom} if percent else {})},
            "short_by": short, "points_needed": needed, "reached_on_points": value >= goal, "prerequisites": prerequisites,
            "prerequisites_open": sum(1 for p in prerequisites if p["state"] != "accepted"), "candidates": candidates,
            "suggested_points": round(trial_total - total, 2), "reachable": best_value >= goal,
            "best_possible": {"value": best_value, "total_points": best_total, "level": name_at(best_value)},
            "claims_can_change": a.status in CLAIMING_OPEN,
            "note": "A planning aid worked out from the claims, the assessor's decisions and the framework version. It claims and awards nothing; "
                    "points are given only by the assessor, and a rating needs every prerequisite."}


# ---------------------------------------------------------------- document checklist
def _texts(meta, key):
    value = (meta or {}).get(key)
    return [str(x) for x in value] if isinstance(value, list) else []


def checklist(s, a, v, report):
    """One row per credit: what has to be shown for it (as far as the framework version says) and what has been uploaded."""
    asm = {x.credit_id: x for x in a.assessments}
    evidence = s.query(Evidence).filter_by(application_id=a.id).order_by(Evidence.id).all()
    files = {e.id: (e.versions[-1].filename if e.versions else None) for e in evidence}
    code_of = {c.id: c.code for c in v.credits}
    rows = []
    for c, r in zip(v.credits, report["credits"]):
        x = asm.get(c.id); applies = not (x and x.decision == NA); needed = bool(r["claimed_or_required"])
        rows.append({"credit_id": c.id, "code": c.code, "category": c.category, "name": c.name, "mandatory": bool(c.mandatory), "applies": applies,
                     "why_not": None if applies else x.comment, "max": cap_for(c, x), "claimed": r["claimed"], "needed": needed,
                     "requirements": _texts(c.meta, "evidence_requirements"), "accepted_kinds": _texts(c.meta, "accepted_evidence"),
                     "documents": [{**{k: e[k] for k in ("id", "title", "folder", "status", "expires_on", "versions")}, "file": files.get(e["id"])} for e in r["evidence"]],
                     "evidence_state": r["evidence_state"], "missing": needed and r["evidence_state"] in ("none", "rejected", "expired")})
    today = dt.date.today().isoformat()
    documents = [{"id": e.id, "title": e.title, "folder": e.folder, "expires_on": e.expires_on, "versions": len(e.versions), "file": files[e.id],
                  "status": "Expired" if e.expires_on and today > e.expires_on else e.status,
                  "credits": [code_of[i] for i in (e.credit_ids or []) if i in code_of]} for e in evidence if e.status != "Superseded"]
    needed = [r for r in rows if r["needed"]]
    return {"summary": {"needed": len(needed), "with_document": sum(1 for r in needed if r["documents"]),
                        "accepted": sum(1 for r in needed if r["evidence_state"] == "accepted"), "missing": sum(1 for r in needed if r["missing"]), "documents": len(documents)},
            "requirements_recorded": any(r["requirements"] or r["accepted_kinds"] for r in rows), "rows": rows, "documents": documents}


def checklist_xlsx(d):
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    def put(ws, values):      # text stays text: a title that starts with "=" must not become a formula
        ws.append([ILLEGAL_CHARACTERS_RE.sub("", v)[:32000] if isinstance(v, str) else v for v in values])
        for cell in ws[ws.max_row]:
            if isinstance(cell.value, str): cell.data_type = "s"; cell.alignment = Alignment(vertical="top", wrap_text=True)

    def table(ws, header, widths, rows):
        put(ws, header)
        for cell in ws[1]: cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="1F6E4A")
        for r in rows: put(ws, r)
        for i, width in enumerate(widths): ws.column_dimensions[get_column_letter(i + 1)].width = width
        ws.freeze_panes = "A2"; ws.auto_filter.ref = ws.dimensions

    plan = d["has_plan"]; wb = Workbook(); ws = wb.active; ws.title = "Summary"
    put(ws, [f"Document checklist: {d['application']['building']}"]); ws["A1"].font = Font(bold=True, size=14); ws["A1"].alignment = Alignment()
    n = d["summary"]
    for k, val in (("Application", d["application"]["id"]), ("Status", d["application"]["status"]), ("Framework", d["application"]["framework"]), ("As of", d["as_of"]),
                   ("Credits that need a document", n["needed"]), ("With a document", n["with_document"]), ("Accepted by the assessor", n["accepted"]),
                   ("Still missing", n["missing"]), ("Documents uploaded", n["documents"])):
        put(ws, [k, val])
    put(ws, ["Note", "Prepared from this platform's records. What evidence a credit needs is shown only where the framework version records it."])
    ws.column_dimensions["A"].width = 30; ws.column_dimensions["B"].width = 60

    header = ["Code", "Category", "Credit", "Kind", "Applies", "Max points", "Claimed", "Needed to submit", "Evidence asked for (framework version)",
              "Accepted kinds of evidence", "Documents uploaded", "Evidence state", "Still missing"]
    widths = [10, 18, 34, 13, 14, 9, 9, 10, 44, 28, 40, 20, 9]
    if plan: header += ["Assigned to", "Due", "Plan status", "Note"]; widths += [26, 12, 13, 36]
    rows = []
    for r in d["rows"]:
        t = r.get("task") or {}
        row = [r["code"], r["category"], r["name"], "Prerequisite" if r["mandatory"] else "Points", "yes" if r["applies"] else f"no: {r['why_not'] or ''}",
               r["max"], r["claimed"], "yes" if r["needed"] else "no",
               "\n".join(r["requirements"]) or ("Not recorded in this framework version" if r["applies"] else ""), "\n".join(r["accepted_kinds"]),
               "\n".join(f"{e['title']} [{e['status']}]" for e in r["documents"]), EVIDENCE_WORDS.get(r["evidence_state"], r["evidence_state"]), "YES" if r["missing"] else ""]
        if plan: row += [t.get("assignee") or ("someone no longer on the project" if t.get("assignee_id") else ""), t.get("due"), (t.get("status") or "").replace("_", " "), t.get("note")]
        rows.append(row)
    table(wb.create_sheet("Checklist"), header, widths, rows)
    table(wb.create_sheet("Documents"), ["Document", "Supports credits", "Folder", "Status", "Expires", "Versions", "Latest file"], [40, 24, 20, 20, 12, 9, 36],
          [[e["title"], ", ".join(e["credits"]), e["folder"], e["status"], e["expires_on"], e["versions"], e["file"]] for e in d["documents"]])
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


# ---------------------------------------------------------------- routes
def register(app, *, db, user, need, get_app, member, sees, log, notify, as_system, capabilities, job_defs, terminal):
    """Add the routes to the application. The helpers are create_app's own, so access, audit and notifications behave as elsewhere."""
    capabilities["work_plan"] = ("Plan and assign credit work", ("POST", "PUT", "PATCH", "DELETE"), r"^/applications/\d+/work-plan(/|$)")

    def membership(s, u, b): return None if u.org_id == b.org_id else member(s, u, b.id)
    def people_of(s, b): return as_system(s, lambda: assignable_people(s, b))
    def plan_tasks(s, aid): return {t.credit_code: t for t in s.query(CreditTask).filter_by(application_id=aid)}

    def still_open(a):
        if a.status in terminal: raise HTTPException(409, f"the application is {a.status}; its work plan can no longer be changed")

    def credit_in(s, a, cid, must_apply=True):
        x = next((x for x in a.assessments if x.credit_id == cid), None)
        if not x: raise HTTPException(404, "that credit is not part of this application")
        c = next(c for c in s.get(FrameworkVersion, a.version_id).credits if c.id == cid)
        if must_apply and x.decision == NA: raise HTTPException(409, f"credit {c.code} does not apply to this building")
        return c

    def planner_context(s, u, aid):
        a = get_app(s, aid, u); b = s.get(Building, a.building_id); still_open(a)
        return a, b, plan_level(u, b, membership(s, u, b))

    def only_planners(level):
        if level is None: raise HTTPException(403, "only someone who manages the work plan of this project can do this")

    def apply(s, u, a, t, c, clean):
        """Store one validated change. Returns the task and what it was before."""
        before = (t.assignee_id, t.due, t.status) if t else (None, None, "not_started")
        if not t: t = CreditTask(application_id=a.id, credit_code=c.code, status="not_started"); s.add(t)
        for k, v in clean.items(): setattr(t, k, v)
        if (t.assignee_id, t.due) != before[:2] and u.role in PLANNERS: t.assigned_by = u.id
        t.updated = now(); t.updated_by = u.email
        try: s.flush()
        except IntegrityError:
            s.rollback(); raise HTTPException(409, "someone else changed this work plan at the same moment; reload and try again")
        return t, before

    def stamp(): return f"{now().timestamp():.6f}"

    @app.get("/applications/{aid}/work-plan")
    def work_plan(aid: int, u=Depends(user), s=Depends(db)):
        need(u, *READERS)
        a = get_app(s, aid, u); b = s.get(Building, a.building_id); v = s.get(FrameworkVersion, a.version_id); today = dt.date.today()
        report = AR.build(s, a, today); m = membership(s, u, b); level = plan_level(u, b, m); closed = a.status in terminal
        writer = u.role == "admin" or u.org_id == b.org_id or bool(m and m.access != "view")
        people = people_of(s, b); tasks = plan_tasks(s, aid); asm = {x.credit_id: x for x in a.assessments}; rows = []
        for c, r in zip(v.credits, report["credits"]):
            x = asm.get(c.id); applies = not (x and x.decision == NA); t = tasks.get(c.code)
            mine = bool(t and t.assignee_id == u.id and u.role in ASSIGNABLE)
            rows.append({"credit_id": c.id, "code": c.code, "category": c.category, "name": c.name, "mandatory": bool(c.mandatory), "max": cap_for(c, x),
                         "claimed": r["claimed"], "applies": applies, "needed": r["claimed_or_required"], "evidence_state": r["evidence_state"], "documents": len(r["evidence"]),
                         "can_update": applies and not closed and writer and (level is not None or mine), "task": task_view(t, people, today, closed) if t else None})
        return {"application": {"id": a.id, "status": a.status, "building_id": b.id, "building": b.name, "closed": closed},
                "me": u.id, "can_manage": level is not None and not closed, "statuses": list(STATUSES),
                "assignees": sorted(({"id": uid, "email": x.email, "role": x.role, "source": source} for uid, (x, source) in pickable(level, people).items()), key=lambda p: p["email"]),
                "credits": rows, "summary": summarise(rows)}

    @app.patch("/applications/{aid}/work-plan/{cid}")
    def set_task(aid: int, cid: int, i: TaskIn, u=Depends(user), s=Depends(db)):
        need(u, *ASSIGNABLE, "admin")
        a, b, level = planner_context(s, u, aid); c = credit_in(s, a, cid); today = dt.date.today()
        changes = i.model_dump(exclude_unset=True)
        t = s.query(CreditTask).filter_by(application_id=aid, credit_code=c.code).first()
        if level is None:
            if not t or t.assignee_id != u.id: raise HTTPException(403, "only the person this credit is assigned to, or someone who manages the work plan, can update it")
            if set(changes) - {"status", "note"}: raise HTTPException(403, "you can change the status and note of your own credit; who does it and by when is for whoever manages the work plan")
        people = people_of(s, b)
        clean = check_changes(changes, t, pickable(level, people), today)
        t, (old_assignee, old_due, old_status) = apply(s, u, a, t, c, clean)

        def tell(kind, uid, text, key):
            if uid and uid != u.id and uid in people: notify(s, uid, kind, text, f"app:{a.id}", key)
        credit = f"credit {c.code} ({c.name}) on application #{a.id}, {b.name}"
        if t.assignee_id != old_assignee:
            tell("work_assigned", t.assignee_id, f"You have been assigned {credit}" + (f", due {t.due}" if t.due else "") + ".", f"wpa:{t.id}:{t.assignee_id}:{stamp()}")
        elif t.due != old_due:
            tell("work_assigned", t.assignee_id, f"The due date of {credit} " + (f"is now {t.due}." if t.due else "has been removed."), f"wpa:{t.id}:{t.assignee_id}:{stamp()}")
        if t.status == "blocked" and old_status != "blocked":
            tell("work_blocked", t.assigned_by, f"{u.email} marked {credit} as blocked" + (f": {t.note}" if t.note else "."), f"wpx:{t.id}:{t.assigned_by}:{stamp()}")
        log(s, u.email, "workplan.update", f"app:{aid}", {"credit": c.code, **{k: v for k, v in clean.items() if k != "note"}, "note_changed": "note" in clean})
        s.commit()
        return task_view(t, people, today)

    @app.post("/applications/{aid}/work-plan")
    def set_tasks(aid: int, i: BulkTaskIn, u=Depends(user), s=Depends(db)):
        """The same change for several credits at once. All of them are checked before any is stored."""
        need(u, *PLANNERS)
        a, b, level = planner_context(s, u, aid); only_planners(level); today = dt.date.today()
        ids = list(dict.fromkeys(i.credit_ids))
        if not ids or len(ids) > BULK_MAX: raise HTTPException(422, f"choose between 1 and {BULK_MAX} credits")
        credits = [credit_in(s, a, cid) for cid in ids]
        changes = i.model_dump(exclude_unset=True, exclude={"credit_ids"})
        people = people_of(s, b); allowed = pickable(level, people); tasks = plan_tasks(s, aid)
        cleaned = [check_changes(changes, tasks.get(c.code), allowed, today) for c in credits]
        news = {}
        for c, clean in zip(credits, cleaned):
            t, before = apply(s, u, a, tasks.get(c.code), c, clean)
            if t.assignee_id and (t.assignee_id, t.due) != before[:2]: news.setdefault((t.assignee_id, t.due, t.assignee_id != before[0]), []).append(c.code)
        for (uid, due, fresh), codes in news.items():
            if uid == u.id or uid not in people: continue
            listed = ", ".join(codes[:10]) + (f" and {len(codes) - 10} more" if len(codes) > 10 else "")
            where = f"credit(s) {listed} on application #{a.id}, {b.name}"
            text = f"You have been assigned {where}" + (f", due {due}." if due else ".") if fresh else f"The due date of {where} " + (f"is now {due}." if due else "has been removed.")
            notify(s, uid, "work_assigned", text, f"app:{a.id}", f"wpb:{a.id}:{uid}:{due}:{int(fresh)}:{stamp()}")
        log(s, u.email, "workplan.bulk", f"app:{aid}", {"credits": [c.code for c in credits], **{k: v for k, v in cleaned[0].items() if k != "note"}, "note_changed": "note" in changes})
        s.commit()
        return {"updated": len(credits)}

    @app.delete("/applications/{aid}/work-plan/{cid}")
    def clear_task(aid: int, cid: int, u=Depends(user), s=Depends(db)):
        need(u, *PLANNERS)
        a, b, level = planner_context(s, u, aid); only_planners(level); c = credit_in(s, a, cid, must_apply=False)
        t = s.query(CreditTask).filter_by(application_id=aid, credit_code=c.code).first()
        if not t: raise HTTPException(404, "this credit has no plan")
        s.delete(t); log(s, u.email, "workplan.clear", f"app:{aid}", {"credit": c.code}); s.commit()
        return {"ok": True}

    @app.get("/work-plan/mine")
    def my_work(u=Depends(user), s=Depends(db)):
        """The open credits assigned to the caller, across the applications they can still see."""
        need(u, *ASSIGNABLE, "admin")
        today = dt.date.today(); out = []
        for t in s.query(CreditTask).filter(CreditTask.assignee_id == u.id, CreditTask.status != "done"):
            a = s.get(Application, t.application_id)
            if not a or a.status in terminal: continue
            b = s.get(Building, a.building_id)
            if not b or not (u.role == "admin" or sees(s, u, b)): continue
            c = next((c for c in s.get(FrameworkVersion, a.version_id).credits if c.code == t.credit_code), None)
            x = next((x for x in a.assessments if c and x.credit_id == c.id), None)
            if not x or x.decision == NA: continue
            out.append({"application_id": a.id, "building": b.name, "credit_id": c.id, "code": c.code, "name": c.name, "due": t.due, "status": t.status,
                        "note": t.note or "", "overdue": overdue(t, today)})
        return sorted(out, key=lambda r: (r["due"] is None, r["due"] or "", r["application_id"], r["code"]))

    def with_plan(s, u, a, b, items):
        """Attach each credit's task (by credit code) for callers who may see the work plan."""
        if u.role not in READERS: return False
        people = people_of(s, b); tasks = plan_tasks(s, a.id); today = dt.date.today()
        for item in items:
            t = tasks.get(item["code"])
            item["task"] = task_view(t, people, today, a.status in terminal) if t else None
        return True

    @app.get("/applications/{aid}/target")
    def target(aid: int, level: str | None = None, u=Depends(user), s=Depends(db)):
        a = get_app(s, aid, u); b = s.get(Building, a.building_id); v = s.get(FrameworkVersion, a.version_id)
        report = AR.build(s, a)
        d = target_view(a, v, report, level)
        d["application"] = {"id": a.id, "status": a.status, "building": b.name, "framework": f"{report['framework']['name']} {report['framework']['version']}"}
        d["has_plan"] = with_plan(s, u, a, b, d["candidates"] + d["prerequisites"])
        return d

    def checklist_data(s, u, aid):
        a = get_app(s, aid, u); b = s.get(Building, a.building_id); v = s.get(FrameworkVersion, a.version_id)
        report = AR.build(s, a)
        d = checklist(s, a, v, report)
        d["application"] = {"id": a.id, "status": a.status, "building": b.name, "framework": f"{report['framework']['name']} {report['framework']['version']}"}
        d["as_of"] = report["as_of"]; d["has_plan"] = with_plan(s, u, a, b, d["rows"])
        return d

    @app.get("/applications/{aid}/document-checklist")
    def document_checklist(aid: int, u=Depends(user), s=Depends(db)):
        return checklist_data(s, u, aid)

    @app.get("/applications/{aid}/document-checklist.xlsx")
    def document_checklist_xlsx(aid: int, u=Depends(user), s=Depends(db)):
        d = checklist_data(s, u, aid); log(s, u.email, "report.checklist.xlsx", f"app:{aid}"); s.commit()
        return Response(checklist_xlsx(d), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="document-checklist-{aid}.xlsx"'})

    # overdue notices ride on the daily reminders job, so no new scheduler job is introduced
    every, remind = job_defs["reminders"]
    def reminders_and_work_plan(s):
        out = remind(s)
        created = overdue_notices(s, dt.date.today(), notify, terminal); s.commit()
        return {**(out or {}), "work_plan_overdue": created}
    job_defs["reminders"] = (every, reminders_and_work_plan)

    @app.post("/admin/work-plan/notices")
    def send_overdue_notices(today: str | None = None, u=Depends(user), s=Depends(db)):
        need(u, "admin")
        try: day = dt.date.fromisoformat(today) if today else dt.date.today()
        except ValueError: raise HTTPException(422, "today must be YYYY-MM-DD")
        created = overdue_notices(s, day, notify, terminal); log(s, u.email, "workplan.notices", "system", {"day": day.isoformat(), "created": created}); s.commit()
        return {"created": created}
