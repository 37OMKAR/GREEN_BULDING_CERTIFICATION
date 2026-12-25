"""Credit work plan, target-rating gap view and document checklist (app/features_workplan.py)."""
import datetime as dt, io

from openpyxl import load_workbook

from tests.test_e2e import (c, mail, H, PDF, mkuser, sysdb, _building, _credits, _db, _decide_all, _framework, _under_review, ALL4)   # noqa: F401  (c and mail are fixtures)

OWN, ADM, ASR, AUTH = H("own@abc"), H("admin@platform"), H("asr@cb"), H("auth@cb")
TODAY = dt.date.today()
def day(n): return (TODAY + dt.timedelta(days=n)).isoformat()


def project(c, name="Plan Tower"):
    """A draft application on a new building of ABC Developers, with the credits of the sample framework by code."""
    bid = _building(c, name)
    aid = c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=OWN).json()["id"]
    return bid, aid, _credits(c)


def join_team(c, bid, email, access, role="consultant", org="Outside Consultancy"):
    uid = mkuser(c, email, role=role, org=org)
    r = c.post(f"/buildings/{bid}/team", json={"email": email, "access": access}, headers=OWN); assert r.status_code == 200, r.text
    return uid


def notes(c, email, kind):
    return [n for n in c.get("/notifications", headers=H(email)).json() if n["kind"] == kind]


def row(c, aid, code, who=OWN):
    return next(x for x in c.get(f"/applications/{aid}/work-plan", headers=who).json()["credits"] if x["code"] == code)


# ---------------------------------------------------------------- work plan
def test_assign_update_progress_notify_and_audit(c):
    bid, aid, cr = project(c)
    col = mkuser(c, "col@abc", role="consultant", org="ABC Developers")
    fm = mkuser(c, "fm@abc", role="facility_manager", org="ABC Developers")
    url = f"/applications/{aid}/work-plan"; energy, water = f"{url}/{cr['EN-001']['id']}", f"{url}/{cr['WA-001']['id']}"
    d = c.get(url, headers=OWN).json()
    assert d["can_manage"] and sorted(x["code"] for x in d["credits"]) == sorted(cr) and all(x["task"] is None for x in d["credits"])
    assert {p["email"] for p in d["assignees"]} == {"own@abc", "col@abc", "fm@abc"} and d["summary"]["unassigned"] == 5 and d["summary"]["percent_done"] == 0
    r = c.patch(energy, json={"assignee_id": col, "due": day(14), "status": "in_progress", "note": "  energy model  "}, headers=OWN)
    assert r.status_code == 200, r.text
    assert r.json()["assignee"] == "col@abc" and r.json()["note"] == "energy model" and not r.json()["overdue"]
    got = notes(c, "col@abc", "work_assigned")
    assert len(got) == 1 and "EN-001" in got[0]["message"] and day(14) in got[0]["message"] and got[0]["ref"] == f"app:{aid}"
    assert c.patch(energy, json={"assignee_id": col, "due": day(14)}, headers=OWN).status_code == 200
    assert len(notes(c, "col@abc", "work_assigned")) == 1                          # saving the same again tells nobody twice
    assert c.patch(energy, json={"due": day(20)}, headers=OWN).status_code == 200
    assert any(day(20) in n["message"] for n in notes(c, "col@abc", "work_assigned"))
    # the person a credit is given to reports progress, but cannot hand it on or move the date
    assert c.patch(water, json={"assignee_id": fm, "due": day(7)}, headers=OWN).status_code == 200
    F = H("fm@abc"); d = c.get(url, headers=F).json()
    assert not d["can_manage"] and d["assignees"] == [] and [x["code"] for x in d["credits"] if x["can_update"]] == ["WA-001"]
    assert c.patch(water, json={"status": "blocked", "note": "meter data missing"}, headers=F).status_code == 200
    blocked = notes(c, "own@abc", "work_blocked")
    assert len(blocked) == 1 and "meter data missing" in blocked[0]["message"] and "fm@abc" in blocked[0]["message"]
    for body in ({"assignee_id": col}, {"due": day(30)}, {"status": "done", "due": day(30)}, {"assignee_id": None}):
        assert c.patch(water, json=body, headers=F).status_code == 403, body
    assert c.patch(energy, json={"status": "done"}, headers=F).status_code == 403          # somebody else's credit
    assert c.post(url, json={"credit_ids": [cr["EN-001"]["id"]], "status": "done"}, headers=F).status_code == 403
    assert c.delete(water, headers=F).status_code == 403
    mine = c.get("/work-plan/mine", headers=F).json()
    assert [(m["code"], m["application_id"], m["status"]) for m in mine] == [("WA-001", aid, "blocked")]
    d = c.get(url, headers=OWN).json(); s = d["summary"]
    assert (s["credits"], s["in_progress"], s["blocked"], s["not_started"], s["unassigned"]) == (5, 1, 1, 3, 3)
    assert {p["assignee"]: p["credits"] for p in s["by_assignee"]} == {"col@abc": 1, "fm@abc": 1, None: 3}
    assert row(c, aid, "WA-001")["task"]["updated_by"] == "fm@abc"
    assert c.patch(water, json={"status": "done"}, headers=F).status_code == 200
    assert c.get("/work-plan/mine", headers=F).json() == []
    s = c.get(url, headers=OWN).json()["summary"]; assert s["percent_done"] == 20 and s["done_without_document"] == ["WA-001"]
    acts = [a["action"] for a in c.get("/audit", headers=ADM).json() if a["entity"] == f"app:{aid}"]
    assert acts.count("workplan.update") == 6
    # planning changes no claim, no decision and no status
    after = c.get(f"/applications/{aid}", headers=OWN).json()
    assert after["status"] == "Draft" and all(x["claimed"] == 0 and x["awarded"] is None and x["decision"] == "Pending" for x in after["credits"])


def test_bulk_assignment_and_input_validation(c):
    bid, aid, cr = project(c)
    col = mkuser(c, "col@abc", role="consultant", org="ABC Developers")
    url = f"/applications/{aid}/work-plan"; one = f"{url}/{cr['EN-001']['id']}"
    ids = [cr["EN-P1"]["id"], cr["EN-001"]["id"]]
    r = c.post(url, json={"credit_ids": ids + ids, "assignee_id": col, "due": day(10)}, headers=OWN)
    assert r.status_code == 200 and r.json() == {"updated": 2}, r.text
    got = notes(c, "col@abc", "work_assigned")
    assert len(got) == 1 and "EN-P1, EN-001" in got[0]["message"]                  # one notice for the whole batch
    bad = [{}, {"status": "finished"}, {"status": None}, {"due": "12/01/2027"}, {"due": "2027-02-30"}, {"due": "20270101"}, {"due": day(-1)}, {"due": day(40 * 365)},
           {"note": "x" * 501}, {"note": 5}, {"assignee_id": 99999}, {"assignee_id": "col"}]
    for body in bad: assert c.patch(one, json=body, headers=OWN).status_code == 422, body
    assert c.patch(f"{url}/999999", json={"status": "done"}, headers=OWN).status_code == 404
    water = cr["WA-001"]["id"]
    assert c.post(url, json={"credit_ids": [water, 999999], "status": "done"}, headers=OWN).status_code == 404
    assert row(c, aid, "WA-001")["task"] is None                                    # one bad credit: nothing from the batch is stored
    assert c.post(url, json={"credit_ids": [water], "due": day(-1)}, headers=OWN).status_code == 422
    assert c.post(url, json={"credit_ids": [], "status": "done"}, headers=OWN).status_code == 422
    assert c.post(url, json={"credit_ids": list(range(1, 300)), "status": "done"}, headers=OWN).status_code == 422
    assert c.post(url, json={"credit_ids": [water]}, headers=OWN).status_code == 422
    # a date that has since passed can stay while other things change; only a new past date is refused
    _db(c, "update credit_tasks set due = :d where credit_code = 'EN-001'", d=day(-5))
    assert c.patch(one, json={"due": day(-5), "note": "still waiting"}, headers=OWN).status_code == 200
    assert row(c, aid, "EN-001")["task"]["overdue"]
    # people who cannot be given work
    investor = mkuser(c, "money@abc", role="investor", org="ABC Developers")
    stranger = mkuser(c, "x@rival", role="consultant", org="Rival Estates")
    viewer = join_team(c, bid, "look@firm", "view")
    leaver = mkuser(c, "left@abc", role="consultant", org="ABC Developers"); assert c.post(f"/users/{leaver}/disable", headers=ADM).status_code == 200
    reviewer = mkuser(c, "rev@abc", role="reviewer", org="ABC Developers")
    for who in (investor, stranger, viewer, leaver, reviewer): assert c.patch(one, json={"assignee_id": who}, headers=OWN).status_code == 422, who
    assert c.patch(one, json={"assignee_id": None, "due": None}, headers=OWN).json()["assignee_id"] is None
    assert c.delete(one, headers=OWN).status_code == 200 and c.delete(one, headers=OWN).status_code == 404
    assert row(c, aid, "EN-001")["task"] is None
    acts = [a["action"] for a in c.get("/audit", headers=ADM).json() if a["entity"] == f"app:{aid}"]
    assert "workplan.bulk" in acts and "workplan.clear" in acts


def test_another_organisation_cannot_read_or_write(c):
    bid, aid, cr = project(c)
    url = f"/applications/{aid}/work-plan"; one = f"{url}/{cr['EN-001']['id']}"
    assert c.patch(one, json={"status": "in_progress", "note": "private plan"}, headers=OWN).status_code == 200
    mkuser(c, "x@rival", role="owner", org="Rival Estates"); X = H("x@rival")
    rival = mkuser(c, "rc@rival", role="consultant", org="Rival Estates")
    calls = [("GET", url, None), ("PATCH", one, {"status": "done"}), ("POST", url, {"credit_ids": [cr["EN-001"]["id"]], "status": "done"}), ("DELETE", one, None),
             ("GET", f"/applications/{aid}/target", None), ("GET", f"/applications/{aid}/document-checklist", None), ("GET", f"/applications/{aid}/document-checklist.xlsx", None)]
    for who in (X, H("rc@rival")):
        for method, path, body in calls:
            r = c.request(method, path, json=body, headers=who)
            assert r.status_code == 404 and "private plan" not in r.text, (method, path, r.status_code, r.text[:200])
    assert c.get("/work-plan/mine", headers=X).json() == []
    assert c.patch(one, json={"assignee_id": rival}, headers=OWN).status_code == 422
    assert row(c, aid, "EN-001")["task"]["status"] == "in_progress"
    # a building of the rival cannot be used to reach this application's credits
    rb = c.post("/buildings", json=dict(name="Rival House", category="commercial", lat=20.5, lon=75.5, built_up_area=1000, floors=2), headers=X).json()["id"]
    ra = c.post("/applications", json={"building_id": rb, "version_id": c.vid}, headers=X).json()["id"]
    assert c.patch(f"/applications/{ra}/work-plan/{cr['EN-001']['id']}", json={"status": "done"}, headers=X).status_code == 200
    assert row(c, aid, "EN-001")["task"]["status"] == "in_progress"                  # plans are per application
    assert c.get("/applications", headers=X).json()[0]["id"] == ra


def test_project_team_access_and_who_sees_which_people(c):
    bid, aid, cr = project(c)
    url = f"/applications/{aid}/work-plan"; one = f"{url}/{cr['EN-001']['id']}"
    owner_id = next(p["id"] for p in c.get(url, headers=OWN).json()["assignees"] if p["email"] == "own@abc")
    viewer = join_team(c, bid, "look@firm", "view")
    helper = join_team(c, bid, "help@firm", "contribute")
    lead = join_team(c, bid, "lead@firm", "manage")
    builder = join_team(c, bid, "build@site", "contribute", role="contractor", org="Site Builders")
    money = mkuser(c, "money@abc", role="investor", org="ABC Developers")
    d = c.get(url, headers=H("look@firm")).json()
    assert not d["can_manage"] and d["assignees"] == [] and not any(x["can_update"] for x in d["credits"])
    assert c.patch(one, json={"status": "done"}, headers=H("look@firm")).status_code == 403
    d = c.get(url, headers=H("money@abc")).json(); assert not d["can_manage"] and d["assignees"] == []
    assert c.patch(one, json={"status": "done"}, headers=H("money@abc")).status_code == 403
    # an outside contributor plans with the project team; the owner's own staff are picked by the owner or a project manager
    d = c.get(url, headers=H("help@firm")).json()
    assert d["can_manage"] and {p["email"] for p in d["assignees"]} == {"help@firm", "lead@firm", "build@site"}
    assert c.patch(one, json={"assignee_id": owner_id}, headers=H("help@firm")).status_code == 422
    assert c.patch(one, json={"assignee_id": builder, "due": day(9)}, headers=H("help@firm")).status_code == 200
    assert {p["email"] for p in c.get(url, headers=H("lead@firm")).json()["assignees"]} == {"own@abc", "help@firm", "lead@firm", "build@site"}
    assert c.patch(one, json={"assignee_id": owner_id}, headers=H("lead@firm")).status_code == 200
    assert c.patch(one, json={"note": "kept"}, headers=H("help@firm")).status_code == 200          # keeping the current person is fine
    assert row(c, aid, "EN-001")["task"]["assignee"] == "own@abc"
    # the contractor on the team works on their own credit only
    assert c.patch(one, json={"assignee_id": builder}, headers=OWN).status_code == 200
    assert c.patch(one, json={"status": "in_progress"}, headers=H("build@site")).status_code == 200
    assert c.patch(f"{url}/{cr['WA-001']['id']}", json={"status": "in_progress"}, headers=H("build@site")).status_code == 403
    # once removed from the team they see nothing, and their name is no longer shown
    assert c.delete(f"/buildings/{bid}/team/{builder}", headers=OWN).status_code == 200
    assert c.get(url, headers=H("build@site")).status_code == 404 and c.get("/work-plan/mine", headers=H("build@site")).json() == []
    t = row(c, aid, "EN-001")["task"]; assert t["assignee_id"] == builder and t["assignee"] is None


def test_oversight_roles_do_not_see_the_applicants_planning(c):
    bid, aid, cr, eid = _under_review(c, "Reviewed Plan")
    url = f"/applications/{aid}/work-plan"; one = f"{url}/{cr['EN-001']['id']}"
    assert c.patch(one, json={"status": "blocked", "note": "internal only"}, headers=OWN).status_code == 200
    mkuser(c, "reg@gov", role="regulator", org="Cert Body"); mkuser(c, "rev@cb", role="reviewer", org="Cert Body")
    for who in (ASR, AUTH, H("reg@gov")):
        assert c.get(url, headers=who).status_code == 403
        assert c.patch(one, json={"status": "done"}, headers=who).status_code == 403
        assert c.post(url, json={"credit_ids": [cr["EN-001"]["id"]], "status": "done"}, headers=who).status_code == 403
        assert c.delete(one, headers=who).status_code == 403
        assert c.get("/work-plan/mine", headers=who).status_code == 403
        for path in ("target", "document-checklist"):                      # these hold nothing the application itself does not
            r = c.get(f"/applications/{aid}/{path}", headers=who); assert r.status_code == 200, (path, r.text)
            assert r.json()["has_plan"] is False and "internal only" not in r.text and '"task"' not in r.text
    assert c.get(url, headers=H("rev@cb")).status_code in (403, 404)          # not the assigned reviewer
    assert c.get(f"/applications/{aid}/target", headers=H("rev@cb")).status_code == 404
    x = load_workbook(io.BytesIO(c.get(f"/applications/{aid}/document-checklist.xlsx", headers=ASR).content))
    assert "Assigned to" not in [v.value for v in x["Checklist"][1]] and "internal only" not in str([[v.value for v in r] for r in x["Checklist"]])
    assert c.get(url, headers=ADM).status_code == 200


def test_closed_applications_cannot_be_planned(c):
    bid, aid, cr = project(c)
    url = f"/applications/{aid}/work-plan"; one = f"{url}/{cr['EN-001']['id']}"
    assert c.patch(one, json={"due": day(1)}, headers=OWN).status_code == 200
    assert c.post(f"/applications/{aid}/withdraw", json={"reason": "project cancelled"}, headers=OWN).status_code == 200
    assert c.patch(one, json={"status": "done"}, headers=OWN).status_code == 409
    assert c.post(url, json={"credit_ids": [cr["EN-001"]["id"]], "status": "done"}, headers=OWN).status_code == 409
    assert c.delete(one, headers=OWN).status_code == 409
    d = c.get(url, headers=OWN).json()
    assert d["application"]["closed"] and not d["can_manage"] and not any(x["can_update"] for x in d["credits"])
    assert c.post("/admin/work-plan/notices", params={"today": day(30)}, headers=ADM).json() == {"created": 0}


def test_credits_that_do_not_apply_are_not_planned(c):
    vid = _framework(c, "COND", [{"code": "HR-001", "category": "Site", "name": "High rise only", "mandatory": False, "max_points": 5, "condition": {"min_floors": 40}}])
    bid = _building(c, "Low Block"); aid = c.post("/applications", json={"building_id": bid, "version_id": vid}, headers=OWN).json()["id"]
    cr = _credits(c, vid); url = f"/applications/{aid}/work-plan"
    x = next(x for x in c.get(url, headers=OWN).json()["credits"] if x["code"] == "HR-001")
    assert not x["applies"] and not x["can_update"]
    assert c.patch(f"{url}/{cr['HR-001']['id']}", json={"status": "done"}, headers=OWN).status_code == 409
    assert c.post(url, json={"credit_ids": [cr["HR-001"]["id"]], "status": "done"}, headers=OWN).status_code == 409
    assert c.get(url, headers=OWN).json()["summary"]["credits"] == 5
    assert "HR-001" not in [k["code"] for k in c.get(f"/applications/{aid}/target", headers=OWN).json()["candidates"]]


def test_the_plan_survives_a_move_to_a_newer_framework_version(c):
    bid, aid, cr = project(c)
    assert c.patch(f"/applications/{aid}/work-plan/{cr['WA-001']['id']}", json={"note": "keep me", "due": day(40)}, headers=OWN).status_code == 200
    new = _framework(c, "SAMPLE", version="2.0")
    r = c.post(f"/applications/{aid}/move-version", json={"version_id": new, "confirm": True}, headers=OWN); assert r.status_code == 200, r.text
    x = row(c, aid, "WA-001")
    assert x["credit_id"] != cr["WA-001"]["id"] and x["task"]["note"] == "keep me" and x["task"]["due"] == day(40)
    assert c.patch(f"/applications/{aid}/work-plan/{cr['WA-001']['id']}", json={"status": "done"}, headers=OWN).status_code == 404      # the old version's credit


def test_overdue_notices_go_once_to_those_who_can_still_act(c):
    bid, aid, cr = project(c)
    col = mkuser(c, "col@abc", role="consultant", org="ABC Developers")
    ext = join_team(c, bid, "ext@firm", "contribute")
    url = f"/applications/{aid}/work-plan"
    def plan(code, who=OWN, **kw): assert c.patch(f"{url}/{cr[code]['id']}", json=kw, headers=who).status_code == 200
    plan("EN-001", assignee_id=col, due=day(2)); plan("WA-001", assignee_id=ext, due=day(2)); plan("SITE-P1", due=day(2))
    plan("WS-001", assignee_id=col, due=day(2), status="done")
    run = lambda d: c.post("/admin/work-plan/notices", params={"today": d}, headers=ADM).json()["created"]
    assert run(day(2)) == 0                                             # due today is not overdue yet
    assert run(day(3)) == 5 and run(day(3)) == 0                        # assignee and planner, once each; nothing for finished work
    assert len(notes(c, "col@abc", "work_overdue")) == 1 and "assigned to you" in notes(c, "col@abc", "work_overdue")[0]["message"]
    assert len(notes(c, "ext@firm", "work_overdue")) == 1
    owner = [n["message"] for n in notes(c, "own@abc", "work_overdue")]
    assert len(owner) == 3 and any("col@abc" in m for m in owner) and any("not assigned to anyone" in m for m in owner)
    assert c.delete(f"/buildings/{bid}/team/{ext}", headers=OWN).status_code == 200
    plan("WA-001", due=day(5))                                          # a new date can become overdue again
    assert run(day(6)) == 1 and len(notes(c, "ext@firm", "work_overdue")) == 1            # someone who left the project is not told
    # nobody who can act is named: the owning organisation's owners and consultants hear of it
    plan("EN-P1", who=ADM, due=day(8))
    assert run(day(9)) == 2
    assert [n for n in notes(c, "col@abc", "work_overdue") if "EN-P1" in n["message"]]
    assert c.post("/admin/work-plan/notices", headers=OWN).status_code == 403
    assert c.post("/admin/work-plan/notices", params={"today": "soon"}, headers=ADM).status_code == 422


def test_overdue_notices_run_with_the_daily_reminders_job(c, mail):
    bid, aid, cr = project(c)
    assert c.patch(f"/applications/{aid}/work-plan/{cr['EN-001']['id']}", json={"due": day(1)}, headers=OWN).status_code == 200
    _db(c, "update credit_tasks set due = :d", d=day(-3))
    r = c.post("/admin/scheduler/run", json={"job": "reminders"}, headers=ADM).json()["results"]
    done = next(x for x in r if x["job"] == "reminders"); assert done["ran"] and done["status"] == "ok", done
    assert '"work_plan_overdue": 1' in done["detail"] and '"created": 0' in done["detail"]
    assert len(notes(c, "own@abc", "work_overdue")) == 1
    assert [m.subject for m in _outbox(c) if m.kind == "work_overdue"]


def _outbox(c):
    from app.models import EmailOutbox
    s = sysdb(c)
    try: return s.query(EmailOutbox).all()
    finally: s.close()


def test_custom_role_can_take_away_planning_and_exports(c):
    bid, aid, cr = project(c)
    uid = mkuser(c, "lim@abc", role="consultant", org="ABC Developers"); who = H("lim@abc")
    url = f"/applications/{aid}/work-plan"; one = f"{url}/{cr['EN-001']['id']}"
    assert c.patch(one, json={"status": "in_progress"}, headers=who).status_code == 200
    assert "work_plan" in [x["key"] for x in c.get("/admin/capabilities", headers=ADM).json()]
    def profile(*deny):
        rid = c.post("/admin/custom-roles", json={"name": "without " + " ".join(deny), "base_role": "consultant", "denied": list(deny)}, headers=ADM).json()["id"]
        assert c.put(f"/users/{uid}", json={"custom_role_id": rid}, headers=ADM).status_code == 200
    def refused(method, path, body=None):
        r = c.request(method, path, json=body, headers=who); return r.status_code == 403 and "role profile" in r.text
    profile("work_plan", "exports")
    assert refused("PATCH", one, {"status": "done"}) and refused("DELETE", one) and refused("POST", url, {"credit_ids": [cr["EN-001"]["id"]], "status": "done"})
    assert refused("GET", f"/applications/{aid}/document-checklist.xlsx")
    assert c.get(url, headers=who).status_code == 200 and c.get(f"/applications/{aid}/document-checklist", headers=who).status_code == 200
    profile("read_only")
    assert refused("PATCH", one, {"status": "done"}) and row(c, aid, "EN-001")["task"]["status"] == "in_progress"


# ---------------------------------------------------------------- target rating
def claimed(c, aid):
    return {x["code"]: x["claimed"] for x in c.get(f"/applications/{aid}", headers=OWN).json()["credits"]}


def test_target_gap_names_points_prerequisites_and_credits_without_changing_anything(c):
    bid, aid, cr = project(c); url = f"/applications/{aid}/target"
    d = c.get(url, headers=OWN).json()
    assert d["target"] == {"name": "Certified", "min_points": 10} and d["points_needed"] == 10 and d["current"]["value"] == 0 and d["reachable"]
    assert [p["state"] for p in d["prerequisites"]] == ["no_document", "no_document"] and d["prerequisites_open"] == 2
    assert [(x["code"], x["available"]) for x in d["candidates"]] == [("EN-001", 20), ("WA-001", 15), ("WS-001", 10)]
    assert [x["code"] for x in d["candidates"] if x["suggested"]] == ["EN-001"] and d["suggested_points"] == 20
    d = c.get(url, params={"level": "gold"}, headers=OWN).json()
    assert d["points_needed"] == 30 and [x["code"] for x in d["candidates"] if x["suggested"]] == ["EN-001", "WA-001"]
    assert d["best_possible"] == {"value": 45, "total_points": 45, "level": "Gold"}
    assert c.get(url, params={"level": "Platinum"}, headers=OWN).status_code == 422
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 15}, headers=OWN).status_code == 200
    up = c.post(f"/applications/{aid}/evidence", json=dict(title="Waste plan", filename="w.pdf", content_base64=PDF("ws"), credit_ids=[cr["WS-001"]["id"], cr["EN-P1"]["id"]]), headers=OWN)
    assert up.status_code == 200
    before = claimed(c, aid)
    d = c.get(url, headers=OWN).json()
    assert d["current"]["value"] == 15 and d["target"]["name"] == "Silver" and d["points_needed"] == 5 and d["claims_can_change"]
    # a credit with a document already uploaded comes first, then the larger ones
    assert [x["code"] for x in d["candidates"]] == ["WS-001", "WA-001", "EN-001"] and [x["code"] for x in d["candidates"] if x["suggested"]] == ["WS-001"]
    assert next(p for p in d["prerequisites"] if p["code"] == "EN-P1")["state"] == "awaiting_assessment"
    assert claimed(c, aid) == before and c.get(f"/applications/{aid}", headers=OWN).json()["status"] == "Draft"


def test_target_gap_counts_awards_and_refusals_during_assessment(c):
    bid, aid, cr, eid = _under_review(c, "Assessed", claims=(("EN-001", 20), ("WA-001", 12)))
    assert c.post(f"/evidence/{eid}/status", params={"status": "Accepted"}, headers=ASR).status_code == 200
    dec = lambda code, decision, pts: c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[code]["id"], decision=decision, awarded_points=pts, comment="see the report"), headers=ASR)
    assert dec("EN-001", "Accepted", 12).status_code == 200 and dec("WA-001", "Rejected", 0).status_code == 200 and dec("SITE-P1", "Accepted", 0).status_code == 200
    d = c.get(f"/applications/{aid}/target", params={"level": "Gold"}, headers=OWN).json()
    assert d["current"]["value"] == 12 and d["points_needed"] == 18 and not d["claims_can_change"]
    codes = {x["code"]: x for x in d["candidates"]}
    assert "EN-001" not in codes and codes["WA-001"]["available"] == 15 and "the assessor refused the earlier claim" in codes["WA-001"]["notes"]
    assert {p["code"]: p["state"] for p in d["prerequisites"]} == {"SITE-P1": "accepted", "EN-P1": "awaiting_assessment"}


def test_target_gap_respects_category_limits_and_percentage_systems(c):
    vid = _framework(c, "PCT", [{"code": "EN-002", "category": "Energy", "name": "Renewables", "mandatory": False, "max_points": 60}],
                     levels=[{"name": "One", "min_points": 40, "unit": "percent"}, {"name": "Two", "min_points": 70, "unit": "percent"}, {"name": "Top", "min_points": 95, "unit": "percent"}],
                     rules={"category_caps": {"Energy": 65}})
    bid = _building(c, "Percent House"); aid = c.post("/applications", json={"building_id": bid, "version_id": vid}, headers=OWN).json()["id"]
    cr = _credits(c, vid); url = f"/applications/{aid}/target"
    d = c.get(url, params={"level": "Two"}, headers=OWN).json()
    assert d["unit"] == "percent" and d["current"]["applicable_points"] == 105 and d["short_by"] == 70 and d["points_needed"] == 73.5
    assert [x["code"] for x in d["candidates"] if x["suggested"]] == ["EN-002", "EN-001", "WA-001"]      # EN-001 adds only what the Energy limit leaves
    assert d["suggested_points"] == 80
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=OWN).status_code == 200
    d = c.get(url, params={"level": "Top"}, headers=OWN).json()
    assert next(x for x in d["candidates"] if x["code"] == "EN-002")["adds"] == 45 and not d["reachable"]
    assert d["best_possible"] == {"value": 85.71, "total_points": 90, "level": "Two"}
    # the gap view's figure is the scoring engine's own
    assert c.get(url, headers=OWN).json()["current"]["value"] == c.get(f"/applications/{aid}/score", headers=OWN).json()["percentile"]


# ---------------------------------------------------------------- document checklist
def test_document_checklist_and_spreadsheet(c):
    vid = _framework(c, "DOCS", [{"code": "DC-001", "category": "Site", "name": "Drainage", "mandatory": False, "max_points": 2,
                                  "meta": {"evidence_requirements": ["Drainage drawing"], "accepted_evidence": ["Drawing", "Photo"]}}])
    bid = _building(c, "Paper Trail"); aid = c.post("/applications", json={"building_id": bid, "version_id": vid}, headers=OWN).json()["id"]
    cr = _credits(c, vid); url = f"/applications/{aid}/document-checklist"
    col = mkuser(c, "col@abc", role="consultant", org="ABC Developers")
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 10}, headers=OWN).status_code == 200
    assert c.patch(f"/applications/{aid}/work-plan/{cr['EN-001']['id']}", json={"assignee_id": col, "due": day(5), "note": "=1+1"}, headers=OWN).status_code == 200
    up = c.post(f"/applications/{aid}/evidence", json=dict(title='=HYPERLINK("http://example.org","x")', filename="model.pdf", content_base64=PDF("x"), credit_ids=[cr["EN-001"]["id"]]), headers=OWN)
    assert up.status_code == 200, up.text
    d = c.get(url, headers=OWN).json()
    rows = {x["code"]: x for x in d["rows"]}
    assert d["summary"] == {"needed": 3, "with_document": 1, "accepted": 0, "missing": 2, "documents": 1} and d["requirements_recorded"] and d["has_plan"]
    assert rows["EN-001"]["needed"] and not rows["EN-001"]["missing"] and rows["EN-001"]["documents"][0]["file"] == "model.pdf" and rows["EN-001"]["task"]["assignee"] == "col@abc"
    assert rows["SITE-P1"]["missing"] and not rows["WA-001"]["needed"]
    assert rows["DC-001"]["requirements"] == ["Drainage drawing"] and rows["DC-001"]["accepted_kinds"] == ["Drawing", "Photo"] and rows["EN-001"]["requirements"] == []
    r = c.get(url + ".xlsx", headers=OWN)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"] and f"document-checklist-{aid}.xlsx" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content)); assert wb.sheetnames == ["Summary", "Checklist", "Documents"]
    head = [x.value for x in wb["Checklist"][1]]; table = {row[0].value: {h: cell for h, cell in zip(head, row)} for row in wb["Checklist"].iter_rows(min_row=2)}
    assert table["DC-001"]["Evidence asked for (framework version)"].value == "Drainage drawing"
    assert table["WA-001"]["Evidence asked for (framework version)"].value == "Not recorded in this framework version"
    assert table["SITE-P1"]["Still missing"].value == "YES" and table["EN-001"]["Assigned to"].value == "col@abc" and table["EN-001"]["Due"].value == day(5)
    # what people typed stays text: no formula is created from a title or a note
    for ws in wb: assert not [cell.coordinate for row in ws.iter_rows() for cell in row if cell.data_type == "f"], ws.title
    assert table["EN-001"]["Note"].value == "=1+1" and table["EN-001"]["Documents uploaded"].value.startswith("=HYPERLINK(")
    assert wb["Documents"]["A2"].value.startswith("=HYPERLINK(") and wb["Documents"]["B2"].value == "EN-001"
    assert "report.checklist.xlsx" in [a["action"] for a in c.get("/audit", headers=ADM).json() if a["entity"] == f"app:{aid}"]


# ---------------------------------------------------------------- portal script
def test_portal_script_follows_the_content_security_policy(c):
    import pathlib, re
    r = c.get("/static/features.js"); assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    js = r.text
    assert not re.search(r"(?<=\s)on(click|change|submit|input|keydown|keyup|load|error)=[\"']", js) and "eval(" not in js and "new Function" not in js
    ui = (pathlib.Path("app") / "static" / "ui.js").read_text()
    declared = set(re.findall(r"^(?:async )?function (\w+)", js, re.M))
    top = declared | set(re.findall(r"^const (\w+)", js, re.M))
    used = {m.group(1) for m in re.finditer(r"""data-(?:click|change|submit)=["']([A-Za-z_$][\w$]*)\(""", js)}
    shared = set(re.search(r"^const ACT=\{(.*?)\};", ui, re.M | re.S).group(1).split(","))
    assert used and not used - declared - shared, sorted(used - declared - shared)
    # a second declaration of a name already in ui.js would stop the whole portal from loading
    theirs = set(re.findall(r"^(?:async )?function (\w+)", ui, re.M)) | set(re.findall(r"^(?:const|let) ([\w$]+)", ui, re.M))
    assert not top & theirs, sorted(top & theirs)
    assert all(n.startswith(("pln", "PLN", "planScreen")) for n in top), sorted(top)
