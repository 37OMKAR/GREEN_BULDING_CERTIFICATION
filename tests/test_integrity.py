"""Integrity, business-rule and workflow regressions found by walking every lifecycle through the API."""
import base64, io, json, os, pathlib, threading, time, zipfile
import pytest
from tests.test_e2e import (c, H, PDF, FW, ALL4, A_, O_, ASR_, AU_, pg_only, issue_cert, _building, _credits, _decide_all, _framework, _db)   # noqa: F401  (c is a fixture)

DATA = pathlib.Path(__file__).parent.parent / "data" / "frameworks"


def _user(c, email, role, org="Cert Body"):
    orgs = {o["name"]: o["id"] for o in c.get("/orgs", headers=A_).json()}
    r = c.post("/users", json={"email": email, "role": role, "org_id": orgs[org]}, headers=A_); assert r.status_code == 200, r.text
    return H(email)


def _upload(c, aid, cr, codes, tag, **kw):
    body = dict(title="Pack", filename="a.pdf", content_base64=PDF(f"{tag}-{'-'.join(codes)}"), credit_ids=[cr[k]["id"] for k in codes]); body.update(kw)
    r = c.post(f"/applications/{aid}/evidence", json=body, headers=O_); assert r.status_code == 200, r.text
    return r.json()["evidence_id"]


def _apply(c, name, claims=(("EN-001", 20),), evidence=ALL4, vid=None, submit=True, **building):
    """A building and an application with one evidence file mapped to `evidence`; submitted and assigned to asr@cb unless submit=False."""
    bid = _building(c, name, **building)
    r = c.post("/applications", json={"building_id": bid, "version_id": vid or c.vid}, headers=O_); assert r.status_code == 200, r.text
    aid = r.json()["id"]; cr = _credits(c, vid)
    for k, p in claims: assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=O_).status_code == 200
    eid = _upload(c, aid, cr, evidence, name)
    if submit: _send(c, aid)
    return bid, aid, cr, eid


def _send(c, aid):
    r = c.post(f"/applications/{aid}/submit", headers=O_); assert r.status_code == 200, r.text
    r = c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=AU_); assert r.status_code == 200, r.text


def _ready(c, name, **kw):
    bid, aid, cr, eid = _apply(c, name, **kw)
    _decide_all(c, aid, cr, eid, ALL4)
    r = c.post(f"/applications/{aid}/recommend", headers=ASR_); assert r.status_code == 200, r.text
    return bid, aid, cr, eid


def _verify(c, eid, status="Accepted", who=ASR_): return c.post(f"/evidence/{eid}/status", params={"status": status}, headers=who)
def _decide(c, aid, cr, code, decision="Accepted", points=0, who=ASR_):
    return c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[code]["id"], decision=decision, awarded_points=points, comment="checked against the file"), headers=who)
def _recommend(c, aid, who=ASR_): return c.post(f"/applications/{aid}/recommend", headers=who)
def _status(c, aid): return c.get(f"/applications/{aid}", headers=A_).json()["status"]
def _line(c, aid, code): return next(x for x in c.get(f"/applications/{aid}", headers=A_).json()["credits"] if x["code"] == code)
def _evidence(c, aid): return {e["id"]: e for e in c.get(f"/applications/{aid}/evidence", headers=A_).json()}
def _reason(url, c, who, text="a reason that is long enough"): return c.post(url, json={"reason": text}, headers=who)


def _ask(c, aid, text="Please reconcile the figures"):
    r = c.post(f"/applications/{aid}/observations", json={"issue": text}, headers=ASR_); assert r.status_code == 200, r.text
    return r.json()["id"]


def _answer(c, oid): assert c.post(f"/observations/{oid}/messages", json={"body": "Figures revised"}, headers=O_).status_code == 200


# ---- claims, evidence and decisions ----
def test_a_claim_changed_after_its_decision_must_be_decided_again(c):
    bid, aid, cr, eid = _apply(c, "Reclaim", claims=(("EN-001", 20), ("WA-001", 12)))
    _decide_all(c, aid, cr, eid, ALL4)
    oid = _ask(c, aid); _answer(c, oid)
    for code, pts in (("EN-001", 5), ("WA-001", 12)):      # one claim changed, one re-sent unchanged
        assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr[code]["id"], "points": pts}, headers=O_).status_code == 200
    en, wa = _line(c, aid, "EN-001"), _line(c, aid, "WA-001")
    assert (en["decision"], en["awarded"], en["claimed"]) == ("Pending", None, 5) and wa["decision"] == "Accepted"
    assert c.post(f"/applications/{aid}/resubmit", headers=O_).status_code == 200
    assert c.post(f"/observations/{oid}/close", headers=ASR_).status_code == 200
    assert _recommend(c, aid).status_code == 409            # the changed claim has no decision yet
    assert _decide(c, aid, cr, "EN-001", points=5).status_code == 200 and _recommend(c, aid).status_code == 200


def test_no_points_without_accepted_evidence(c):
    bid, aid, cr, eid = _apply(c, "No Proof", evidence=("SITE-P1", "EN-P1", "EN-001"))
    _decide_all(c, aid, cr, eid, ("SITE-P1", "EN-P1", "EN-001"))
    oid = _ask(c, aid); _answer(c, oid)
    # a credit first claimed during clarification needs evidence, exactly as at first submission
    claim = lambda p: c.post(f"/applications/{aid}/claims", json={"credit_id": cr["WA-001"]["id"], "points": p}, headers=O_)
    assert claim(12).status_code == 200
    r = c.post(f"/applications/{aid}/resubmit", headers=O_)
    assert r.status_code == 422 and any(g.startswith("WA-001") for g in r.json()["detail"]["gaps"])
    assert claim(0).status_code == 200 and c.post(f"/applications/{aid}/resubmit", headers=O_).status_code == 200
    c.post(f"/observations/{oid}/close", headers=ASR_)
    # nor can points be awarded for a credit nobody has evidenced
    assert _decide(c, aid, cr, "WS-001", points=10).status_code == 200
    r = _recommend(c, aid); assert r.status_code == 409 and "WS-001" in r.json()["detail"]
    assert _decide(c, aid, cr, "WS-001", "Rejected").status_code == 200 and _recommend(c, aid).status_code == 200


def test_recommendation_needs_the_evidence_verified(c):
    bid, aid, cr, eid = _apply(c, "Unverified")
    for code, pts in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20)): assert _decide(c, aid, cr, code, points=pts).status_code == 200
    r = _recommend(c, aid)                                  # recommending here used to strand the application: approval refused it and the assessor could no longer verify
    assert r.status_code == 409 and "evidence" in r.json()["detail"] and _status(c, aid) == "Under review"
    assert _verify(c, eid).status_code == 200 and _recommend(c, aid).status_code == 200


def test_rejected_evidence_does_not_block_certification_for_good(c):
    bid, aid, cr, good = _apply(c, "Extra File", submit=False)
    bad = _upload(c, aid, cr, ("EN-001",), "wrong draft"); _send(c, aid)
    assert _verify(c, good).status_code == 200 and _verify(c, bad, "Rejected").status_code == 200
    for code, pts in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20)): _decide(c, aid, cr, code, points=pts)
    assert _recommend(c, aid).status_code == 200
    r = c.post(f"/applications/{aid}/approve", headers=AU_); assert r.status_code == 200, r.text
    # but a credit whose only evidence was rejected cannot be awarded
    bid, aid, cr, eid = _apply(c, "Only File")
    for code, pts in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20)): _decide(c, aid, cr, code, points=pts)
    _verify(c, eid, "Rejected")
    r = _recommend(c, aid); assert r.status_code == 409 and "EN-001" in r.json()["detail"]


def test_authority_can_send_back_an_application_that_can_no_longer_be_approved(c):
    bid, aid, cr, eid = _ready(c, "Lapsed")
    _db(c, "update evidence set expires_on='2000-01-01' where id=:i", i=eid)      # it expired while waiting for approval
    assert c.post(f"/applications/{aid}/approve", headers=AU_).status_code == 422
    assert _reason(f"/applications/{aid}/return", c, ASR_).status_code == 403
    assert c.post(f"/applications/{aid}/return", json={"reason": "no"}, headers=AU_).status_code == 422
    r = _reason(f"/applications/{aid}/return", c, AU_, "The evidence has expired"); assert r.status_code == 200 and r.json()["status"] == "Under review"
    assert _reason(f"/applications/{aid}/return", c, AU_).status_code == 409
    assert "approval_returned" in [n["kind"] for n in c.get("/notifications", headers=ASR_).json()]
    oid = _ask(c, aid, "Upload a current report")
    _upload(c, aid, cr, ALL4, "renewed", evidence_id=eid, expires_on="2999-01-01")
    _answer(c, oid)
    assert c.post(f"/applications/{aid}/resubmit", headers=O_).status_code == 200
    c.post(f"/observations/{oid}/close", headers=ASR_)
    assert _verify(c, eid).status_code == 200 and _recommend(c, aid).status_code == 200
    assert c.post(f"/applications/{aid}/approve", headers=AU_).status_code == 200


def test_evidence_mapping_cannot_change_outside_the_editing_stages(c):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); p = canvas.Canvas(buf)
    p.drawString(50, 800, "Waste management plan: segregation, composting and recycling of waste"); p.drawString(50, 786, "Water efficiency fixtures and waste diversion 80 percent"); p.save()
    bid, aid, cr, eid = _apply(c, "Mapped", evidence=("SITE-P1", "EN-P1", "EN-001"), submit=False)
    r = c.post(f"/applications/{aid}/evidence", json=dict(title="Waste management plan", filename="waste.pdf", content_base64=base64.b64encode(buf.getvalue()).decode(), credit_ids=[cr["SITE-P1"]["id"]]), headers=O_)
    doc = r.json()["evidence_id"]; _send(c, aid)
    x = c.post(f"/evidence/{doc}/extractions", headers=O_).json()
    cid = next(g["credit_id"] for g in x["suggestions"] if g["credit_id"] != cr["SITE-P1"]["id"])
    accept = lambda who: c.post(f"/extractions/{x['id']}/suggestions/{cid}", json={"decision": "accept"}, headers=who)
    assert accept(O_).status_code == 409                     # submitted: the applicant's package is frozen
    _decide_all(c, aid, cr, eid, ("SITE-P1", "EN-P1", "EN-001")); _verify(c, doc)
    oid = _ask(c, aid)
    assert accept(O_).status_code == 200                     # clarification: the applicant may remap, and the file must be verified again
    assert _evidence(c, aid)[doc]["status"] == "Pending verification"
    _answer(c, oid); c.post(f"/applications/{aid}/resubmit", headers=O_); c.post(f"/observations/{oid}/close", headers=ASR_)
    _verify(c, doc); assert _recommend(c, aid).status_code == 200 and c.post(f"/applications/{aid}/approve", headers=AU_).status_code == 200
    before = _evidence(c, aid)[doc]["credit_ids"]
    other = next((g["credit_id"] for g in x["suggestions"] if g["credit_id"] not in before), cid)
    for who in (O_, ASR_, A_):
        assert c.post(f"/extractions/{x['id']}/suggestions/{other}", json={"decision": "accept"}, headers=who).status_code == 409
    assert _evidence(c, aid)[doc]["credit_ids"] == before


# ---- conflicts of interest and reassignment ----
def test_an_authority_with_a_stake_in_the_building_cannot_decide_it(c):
    mine = _user(c, "au@abc", "authority", "ABC Developers"); third = _user(c, "au3@cb", "authority")
    bid, aid, cr, eid = _ready(c, "Own Goal")
    r = c.post(f"/applications/{aid}/approve", headers=mine); assert r.status_code == 409 and "conflict of interest" in r.json()["detail"]
    assert _reason(f"/applications/{aid}/reject", c, mine).status_code == 409 and _reason(f"/applications/{aid}/return", c, mine).status_code == 409
    assert _reason(f"/applications/{aid}/reject", c, AU_).status_code == 200
    x = c.post(f"/applications/{aid}/appeal", json={"reason": "The assessment overlooked our revised model"}, headers=O_).json()["id"]
    decide = lambda who: c.post(f"/appeals/{x}/decide", json={"outcome": "uphold", "note": "the rejection stands after review"}, headers=who)
    assert decide(mine).status_code == 409 and decide(third).status_code == 200
    bid, aid, cr, eid = _ready(c, "Own Goal Two")
    num = c.post(f"/applications/{aid}/approve", headers=AU_).json()["certificate"]
    assert c.post(f"/certificates/{num}/suspend", params={"reason": "complaint received"}, headers=AU_).status_code == 200
    assert c.post(f"/certificates/{num}/reinstate", params={"reason": "complaint closed"}, headers=mine).status_code == 409
    assert c.post(f"/certificates/{num}/reinstate", params={"reason": "complaint closed"}, headers=AU_).status_code == 200


def test_work_by_a_conflicted_assessor_does_not_stand(c):
    second = _user(c, "asr2@cb", "assessor")
    bid, aid, cr, eid = _apply(c, "Conflicted")
    _decide_all(c, aid, cr, eid, ALL4)
    assert c.post(f"/applications/{aid}/conflict-declaration", json={"conflict": True, "note": "I advised this developer last year"}, headers=ASR_).status_code == 200
    assert {(x["decision"], x["awarded"]) for x in c.get(f"/applications/{aid}", headers=A_).json()["credits"]} == {("Pending", None)}
    assert _evidence(c, aid)[eid]["status"] == "Pending verification"
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr2@cb"}, headers=AU_).status_code == 200
    assert _recommend(c, aid, second).status_code == 409


def test_reassessment_after_appeal_verifies_evidence_afresh(c):
    third = _user(c, "au3@cb", "authority")
    bid, aid, cr, eid = _ready(c, "Afresh")
    assert _reason(f"/applications/{aid}/reject", c, AU_).status_code == 200
    x = c.post(f"/applications/{aid}/appeal", json={"reason": "The assessment overlooked our revised model"}, headers=O_).json()["id"]
    assert c.post(f"/appeals/{x}/decide", json={"outcome": "reassess", "note": "a second assessor should look"}, headers=third).status_code == 200
    assert _evidence(c, aid)[eid]["status"] == "Pending verification"


# ---- states that could be skipped or re-entered ----
def test_reopening_an_observation_pulls_the_application_out_of_technical_review(c):
    rv = _user(c, "rev@cb", "reviewer"); _user(c, "rev2@cb", "reviewer")
    vid = _framework(c, "TECH", requires_technical_review=True)
    bid, aid, cr, eid = _apply(c, "Tech", vid=vid)
    oid = _ask(c, aid); _answer(c, oid); c.post(f"/applications/{aid}/resubmit", headers=O_); c.post(f"/observations/{oid}/close", headers=ASR_)
    _decide_all(c, aid, cr, eid, ALL4)
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "rev@cb"}, headers=AU_).status_code == 200
    assert _recommend(c, aid).json()["status"] == "Technical review"
    assert _reason(f"/observations/{oid}/reopen", c, ASR_).status_code == 200
    assert _status(c, aid) == "Clarification requested"
    assert _reason(f"/applications/{aid}/review/recommend", c, rv).status_code == 409
    _answer(c, oid); c.post(f"/applications/{aid}/resubmit", headers=O_); c.post(f"/observations/{oid}/close", headers=ASR_)
    assert _recommend(c, aid).json()["status"] == "Technical review"
    assert _reason(f"/applications/{aid}/review/recommend", c, rv).status_code == 200
    # once the review is done, the record of who did it cannot be overwritten, nor an observation reopened behind the authority's back
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "rev2@cb"}, headers=AU_).status_code == 409
    assert _reason(f"/observations/{oid}/reopen", c, ASR_).status_code == 409


def test_a_version_withdrawn_from_use_cannot_be_submitted_or_certified(c):
    set_ = lambda vid, state: c.put(f"/framework-versions/{vid}/lifecycle", json={"lifecycle": state, "note": "errata"}, headers=A_)
    codes = {"suspended": 422, "under_validation": 422, "imported": 422, "superseded": 200}      # work started before a newer edition may finish
    for state, expected in codes.items():
        vid = _framework(c, "LC-" + state)
        bid, aid, cr, eid = _apply(c, "LC " + state, vid=vid, submit=False)
        assert set_(vid, state).status_code == 200
        assert c.post(f"/applications/{aid}/submit", headers=O_).status_code == expected, state
    vid = _framework(c, "LC-late")
    bid, aid, cr, eid = _ready(c, "LC late", vid=vid)
    set_(vid, "under_validation")
    r = c.post(f"/applications/{aid}/approve", headers=AU_); assert r.status_code == 422 and "under validation" in str(r.json())


def test_one_open_application_per_building_and_framework(c):
    bid = _building(c, "Twice"); apply = lambda: c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=O_)
    first = apply().json()["id"]
    r = apply(); assert r.status_code == 409 and f"#{first}" in r.json()["detail"]
    other = _framework(c, "OTHER-FW"); assert c.post("/applications", json={"building_id": bid, "version_id": other}, headers=O_).status_code == 200
    assert _reason(f"/applications/{first}/withdraw", c, O_).status_code == 200 and apply().status_code == 200


def test_a_rejected_application_cannot_be_appealed_once_another_replaced_it(c):
    bid, aid, cr, eid = _ready(c, "Replaced")
    assert _reason(f"/applications/{aid}/reject", c, AU_).status_code == 200
    assert c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=O_).status_code == 200
    r = c.post(f"/applications/{aid}/appeal", json={"reason": "The assessment overlooked our revised model"}, headers=O_)
    assert r.status_code == 409 and _status(c, aid) == "Rejected"


def _recert(c, num, name):
    """Drive a recertification application of certificate `num` to Ready for approval."""
    r = c.post(f"/certificates/{num}/recertify", json={}, headers=O_); assert r.status_code == 200, r.text
    aid = r.json()["application_id"]; assert c.post(f"/applications/{aid}/submit", headers=O_).status_code == 200
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=AU_).status_code == 200
    for e in c.get(f"/applications/{aid}/evidence", headers=O_).json(): assert _verify(c, e["id"]).status_code == 200
    for x in c.get(f"/applications/{aid}", headers=O_).json()["credits"]:
        assert c.post(f"/applications/{aid}/decisions", json=dict(credit_id=x["credit_id"], decision="Accepted", awarded_points=x["claimed"], comment="re-verified"), headers=ASR_).status_code == 200
    assert _recommend(c, aid).status_code == 200
    return aid


def test_verification_names_the_certificate_that_actually_replaced_this_one(c):
    num = issue_cert(c, 3); _db(c, "update certificates set valid_until=date('now') where number=:n", n=num) if not os.environ.get("TEST_DATABASE_URL") else _db(c, "update certificates set valid_until=to_char(current_date,'YYYY-MM-DD') where number=:n", n=num)
    refused = _recert(c, num, "one"); assert _reason(f"/applications/{refused}/reject", c, AU_).status_code == 200
    aid = _recert(c, num, "two")
    new = c.post(f"/applications/{aid}/approve", headers=AU_).json()["certificate"]
    assert c.get(f"/verify/{num}").json()["superseded_by"] == new


def test_a_certificate_revoked_during_renewal_is_not_renewed(c):
    num = issue_cert(c, 3); _db(c, "update certificates set valid_until=:d where number=:n", d=time.strftime("%Y-%m-%d"), n=num)
    aid = _recert(c, num, "rev")
    assert c.post(f"/certificates/{num}/revoke", params={"reason": "evidence was falsified"}, headers=AU_).status_code == 200
    r = c.post(f"/applications/{aid}/approve", headers=AU_); assert r.status_code == 422 and "revoked" in str(r.json())


# ---- derived values that went stale ----
def test_an_expired_certificate_is_reported_as_expired_everywhere(c):
    bid, aid, cr, eid = _ready(c, "Old Glory")
    num = c.post(f"/applications/{aid}/approve", headers=AU_).json()["certificate"]
    token = c.put(f"/buildings/{bid}/tenant-portal", json={"enabled": True}, headers=O_).json()["link"].split("/")[-1]
    _db(c, "update certificates set valid_until='2000-01-01' where number=:n", n=num)
    assert c.get(f"/verify/{num}").json()["status"] == "Expired"
    assert [h["status"] for h in c.get(f"/buildings/{bid}/passport", headers=O_).json()["certification_history"]] == ["Expired"]
    assert c.get(f"/applications/{aid}/assessment-report", headers=O_).json()["certificate"]["status"] == "Expired"
    assert c.get(f"/t/{token}/info").json()["certificate"] is None
    r = c.get("/reports/authority", headers=AU_).json()
    assert r["certificate_status"] == {"Expired": 1} and r["ratings"] == {}


def test_draft_applicability_follows_the_building(c):
    vid = _framework(c, "COND", [{"code": "BIG-P", "category": "Site", "name": "large buildings prerequisite", "mandatory": True, "max_points": 0, "condition": {"min_area": 50000}}])
    bid, aid, cr, eid = _apply(c, "Grows", vid=vid, submit=False, built_up_area=1000)
    assert _line(c, aid, "BIG-P")["decision"] == "Not applicable"
    assert c.patch(f"/buildings/{bid}", json={"built_up_area": 90000}, headers=O_).status_code == 200
    assert _line(c, aid, "BIG-P")["decision"] == "Pending"
    r = c.post(f"/applications/{aid}/submit", headers=O_); assert r.status_code == 422 and any(g.startswith("BIG-P") for g in r.json()["detail"]["gaps"])
    assert c.patch(f"/buildings/{bid}", json={"built_up_area": 1000, "category": "industrial"}, headers=O_).status_code == 200
    assert _line(c, aid, "BIG-P")["decision"] == "Not applicable"
    r = c.post(f"/applications/{aid}/submit", headers=O_); assert r.status_code == 422 and "category" in str(r.json())


def test_submission_recomputes_applicability(c):
    vid = _framework(c, "COND3", [{"code": "BIG-P", "category": "Site", "name": "large buildings prerequisite", "mandatory": True, "max_points": 0, "condition": {"min_area": 50000}}])
    bid, aid, cr, eid = _apply(c, "Stale", vid=vid, submit=False, built_up_area=1000)
    _db(c, "update buildings set built_up_area=90000 where id=:i", i=bid)          # changed by an import, a transfer or an older release
    r = c.post(f"/applications/{aid}/submit", headers=O_); assert r.status_code == 422 and any(g.startswith("BIG-P") for g in r.json()["detail"]["gaps"])


# ---- scoring ----
def test_decimal_points_that_add_up_to_a_threshold_reach_it(c):
    bid, aid, cr, eid = _apply(c, "Decimals", claims=(("EN-001", 14.7), ("WA-001", 5.6), ("WS-001", 9.7)), evidence=ALL4 + ("WS-001",), submit=False)
    r = c.get(f"/applications/{aid}/score", headers=O_).json()
    assert (r["total_points"], r["rating"]) == (30.0, "Gold")


def test_a_rejected_prerequisite_is_not_reported_as_met(c):
    bid, aid, cr, eid = _apply(c, "Unmet")
    assert _decide(c, aid, cr, "SITE-P1", "Rejected").status_code == 200
    r = c.get(f"/applications/{aid}/score", headers=ASR_).json()
    assert {p["credit"]: p["met"] for p in r["prerequisites"]}["SITE-P1"] is False and r["rating"] is None


def test_points_cannot_be_awarded_above_the_chosen_path(c):
    vid = _framework(c, "PATHS", [{"code": "PX", "category": "Site", "name": "two routes", "mandatory": False, "max_points": 10, "paths": [{"code": "A", "name": "a", "max_points": 5}, {"code": "B", "name": "b", "max_points": 10}]}])
    bid, aid, cr, eid = _apply(c, "Paths", vid=vid, evidence=ALL4 + ("PX",), submit=False)
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["PX"]["id"], "points": 5, "path": "A"}, headers=O_).status_code == 200
    _send(c, aid)
    assert _decide(c, aid, cr, "PX", points=10).status_code == 422 and _decide(c, aid, cr, "PX", points=5).status_code == 200


def test_an_observation_must_refer_to_a_credit_of_the_application(c):
    vid = _framework(c, "ELSE"); foreign = _credits(c, vid)["EN-001"]["id"]
    bid, aid, cr, eid = _apply(c, "Foreign")
    assert c.post(f"/applications/{aid}/observations", json={"issue": "about another standard", "credit_id": foreign}, headers=ASR_).status_code == 422
    assert c.post(f"/applications/{aid}/observations", json={"issue": "nothing there", "credit_id": 999999}, headers=ASR_).status_code == 422
    assert _status(c, aid) == "Under review"


def test_a_cloned_version_does_not_inherit_the_review_of_the_original(c):
    fw = {k: v for k, v in json.loads((DATA / "igbc_homes.json").read_text()).items() if not k.startswith("_")}
    vid = c.post("/frameworks", json=fw, headers=A_).json()["version_id"]
    assert c.put(f"/framework-versions/{vid}/lifecycle", json={"lifecycle": "validated", "note": "checked against the guide"}, headers=A_).status_code == 200
    n = c.post(f"/framework-versions/{vid}/clone", json={"version": "next"}, headers=A_).json()["version_id"]
    x = c.get(f"/framework-versions/{n}", headers=A_).json()
    assert x["lifecycle"] == "under_validation" and not {"reviewer", "reviewed_at", "review_note"} & set(x["validation"] or {})


# ---- uniqueness ----
def test_duplicate_organisations_versions_and_emails_are_refused(c):
    r = c.post("/orgs", json={"name": "ABC Developers"}, headers=A_); assert r.status_code == 409
    assert c.post("/frameworks", json=FW, headers=A_).status_code == 409
    orgs = {o["name"]: o["id"] for o in c.get("/orgs", headers=A_).json()}
    assert c.post("/users", json={"email": "OWN@abc", "role": "owner", "org_id": orgs["ABC Developers"]}, headers=A_).status_code == 409


def test_csv_import_applies_the_same_duplicate_rule_as_registration(c):
    first = c.post("/buildings", json=dict(name="Geo One", category="commercial", lat=44.0, lon=44.0, built_up_area=10, floors=1), headers=O_); assert first.status_code == 200
    text = "name,category,lat,lon,built_up_area,floors\nGeo Two,commercial,44.00001,44.00001,10,1\nGeo Three,commercial,45.0,45.0,10,1\nGeo Four,commercial,45.00001,45.00001,10,1\n"
    r = c.post("/buildings/import", json={"csv_text": text, "commit": True}, headers=O_).json()
    assert [x["ok"] for x in r["rows"]] == [False, True, False] and r["created"] == 1
    r = c.post("/buildings/import", json={"csv_text": text, "commit": True, "force": True}, headers=O_).json(); assert r["created"] == 3


def test_an_erased_account_cannot_be_brought_back(c):
    _user(c, "gone@abc", "owner", "ABC Developers")
    uid = next(u["id"] for u in c.get("/users", headers=A_).json() if u["email"] == "gone@abc")
    assert c.post(f"/users/{uid}/anonymise", json={"confirm": True}, headers=A_).status_code == 200
    assert c.post(f"/users/{uid}/enable", headers=A_).status_code == 409


# ---- organisation export ----
def _export(c, oid, files=0):
    r = c.get(f"/orgs/{oid}/export", params={"files": files}, headers=A_); assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return z, json.loads(z.read("manifest.json"))


def test_export_leaves_out_quarantined_files(c):
    bid, aid, cr, eid = _apply(c, "Infected")
    oid = c.get(f"/buildings/{bid}", headers=O_).json()["org_id"]
    _db(c, "update file_scans set status='infected'")
    assert c.get(f"/evidence/{eid}/file", headers=O_).status_code == 423
    z, man = _export(c, oid, files=1)
    assert [n for n in z.namelist() if n.startswith("files/")] == ["files/index.json"] and any("quarantine" in n for n in man["notes"])


def test_export_includes_certificate_history_and_marketplace_records(c):
    bid, aid, cr, eid = _ready(c, "Exported")
    num = c.post(f"/applications/{aid}/approve", headers=AU_).json()["certificate"]
    c.post(f"/certificates/{num}/suspend", params={"reason": "complaint received"}, headers=AU_)
    oid = c.get(f"/buildings/{bid}", headers=O_).json()["org_id"]
    mine = c.post("/listings", json=dict(kind="service", title="Energy audits", description="Walk-through and detailed energy audits", contact_email="a@abc.example"), headers=O_); assert mine.status_code == 200, mine.text
    rival = c.post("/orgs", json={"name": "Rival"}, headers=A_).json()["id"]
    c.post("/users", json={"email": "r@rival", "role": "owner", "org_id": rival}, headers=A_)
    theirs = c.post("/listings", json=dict(kind="product", title="Low-flow taps", description="Water efficient taps for offices and homes", contact_email="b@rival.example"), headers=H("r@rival")).json()["id"]
    assert c.post(f"/listings/{mine.json()['id']}/enquiries", json={"message": "Can you quote for two towers?"}, headers=H("r@rival")).status_code == 200
    assert c.post(f"/listings/{theirs}/enquiries", json={"message": "Please send your catalogue"}, headers=O_).status_code == 200
    z, man = _export(c, oid)
    rows = lambda t: [json.loads(l) for l in z.read(f"data/{t}.jsonl").decode().splitlines()]
    assert [(h["certificate_number"], h["to_status"]) for h in rows("cert_status_history")] == [(num, "Suspended")]
    assert [x["title"] for x in rows("listings")] == ["Energy audits"]
    assert sorted(x["message"] for x in rows("enquiries")) == ["Can you quote for two towers?", "Please send your catalogue"]
    assert any("notifications" in n for n in man["not_included"])


# ---- concurrency (row locks exist only on PostgreSQL) ----
@pg_only
def test_concurrent_decisions_on_one_application_are_serialised(c):
    from sqlalchemy import create_engine, text
    from app.models import normalise_url
    bid, aid, cr, eid = _ready(c, "Race")
    bid2, aid2, cr2, eid2 = _ready(c, "Race Two")
    db = create_engine(normalise_url(os.environ["TEST_DATABASE_URL"]))

    def while_locked(sql, app_id, *calls):
        out = []; ts = [threading.Thread(target=lambda f=f: out.append(f())) for f in calls]
        with db.connect() as cx:
            tx = cx.begin(); cx.execute(text(sql), {"a": app_id})
            for t in ts: t.start()
            time.sleep(1.5); tx.commit()
        for t in ts: t.join(30)
        return out
    approve = lambda x: lambda: c.post(f"/applications/{x}/approve", headers=AU_)
    # the applicant withdraws while the authority approves: the approval must see the withdrawal
    r, = while_locked("update applications set status='Withdrawn' where id=:a", aid, approve(aid))
    assert r.status_code == 409 and _status(c, aid) == "Withdrawn"
    # two approvals of the same application: one certificate, and the loser gets a clean refusal
    out = while_locked("select 1 from applications where id=:a for update", aid2, approve(aid2), approve(aid2))
    assert sorted(x.status_code for x in out) == [200, 409]
    db.dispose()
