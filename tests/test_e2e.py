import json, os, pathlib, pytest
os.environ["ALLOW_DEV_HEADER"] = "1"
from fastapi.testclient import TestClient
from app.main import create_app

FW = json.loads((pathlib.Path(__file__).parent.parent / "data/sample_framework.json").read_text())
FW.pop("_note")

def H(e): return {"X-User": e}

@pytest.fixture
def c():
    cl = TestClient(create_app("sqlite:///:memory:"))
    cl.post("/bootstrap", json={"name": "Platform", "type": "platform"})
    a = H("admin@platform")
    dev = cl.post("/orgs", json={"name": "ABC Developers"}, headers=a).json()["id"]
    cert = cl.post("/orgs", json={"name": "Cert Body", "type": "certifier"}, headers=a).json()["id"]
    for e, r, o in [("own@abc", "owner", dev), ("asr@cb", "assessor", cert), ("auth@cb", "authority", cert)]:
        cl.post("/users", json={"email": e, "role": r, "org_id": o}, headers=a)
    vid = cl.post("/frameworks", json=FW, headers=a).json()["version_id"]
    cl.post(f"/framework-versions/{vid}/publish", headers=a)
    cl.vid = vid; return cl

def setup_app(c):
    b = c.post("/buildings", json=dict(name="ABC Tower", category="commercial", lat=19.07, lon=72.87, built_up_area=20000, floors=20), headers=H("own@abc")).json()
    app_id = c.post("/applications", json={"building_id": b["id"], "version_id": c.vid}, headers=H("own@abc")).json()["id"]
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{c.vid}", headers=H("own@abc")).json()["credits"]}
    return b, app_id, cr

def test_full_lifecycle(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    assert b["code"].startswith("GB-")
    # submission blocked until evidence mapped
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o)
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["WA-001"]["id"], "points": 12}, headers=o)
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 422
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content="v1", credit_ids=ids), headers=o).json()
    assert c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content="v1", credit_ids=ids), headers=o).status_code == 409  # duplicate
    assert c.get(f"/applications/{aid}/score", headers=o).json()["basis"] == "indicative"
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    # separation of duties: applicant org cannot be assessor org; assessor from other org ok
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 200
    # observation loop
    ob = c.post(f"/applications/{aid}/observations", json={"issue": "Reconcile water"}, headers=asr).json()
    assert ob["code"] == "OBS-00001"
    c.post(f"/observations/{ob['id']}/respond", params={"response": "revised"}, headers=o)
    rev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a2.pdf", content="v2", credit_ids=ids, evidence_id=ev["evidence_id"], reason="revised water"), headers=o).json()
    assert rev["versions"] == 2  # old version retained
    c.post(f"/observations/{ob['id']}/close", headers=asr)
    c.post(f"/applications/{aid}/resubmit", headers=o)
    # approval blocked before decisions
    c.post(f"/applications/{aid}/recommend", headers=asr)
    assert c.post(f"/applications/{aid}/approve", headers=au).status_code == 422
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)

def test_approval_and_verification(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    for k, p in (("EN-001", 20), ("WA-001", 12)):
        c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content="x", credit_ids=ids), headers=o).json()
    c.post(f"/applications/{aid}/submit", headers=o)
    c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)
    for k, p in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20), ("WA-001", 12)):
        assert c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted", awarded_points=p), headers=asr).status_code == 200
    c.post(f"/applications/{aid}/recommend", headers=asr)
    r = c.post(f"/applications/{aid}/approve", headers=au).json()
    assert r["rating"] == "Gold"  # 32 pts >= 30
    v = c.get(r["verify_url"]).json(); assert v["valid"] and v["rating"] == r["rating"] and "documents" not in v
    c.post(f"/certificates/{r['certificate']}/suspend", params={"reason": "audit"}, headers=au)
    assert c.get(r["verify_url"]).json()["valid"] is False
    assert c.get("/verify/NOPE").json()["valid"] is False

def test_rules(c):
    b, aid, cr = setup_app(c)
    assert c.post("/buildings", json=dict(name="ABC Tower", category="commercial", lat=1, lon=1, built_up_area=1, floors=1), headers=H("own@abc")).status_code == 409
    assert c.put(f"/framework-versions/{c.vid}/credits/1", json={"name": "x"}, headers=H("admin@platform")).status_code == 409  # immutable
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 99}, headers=H("own@abc")).status_code == 422
    assert c.get("/audit", headers=H("own@abc")).status_code == 403
    assert c.get(f"/buildings/{b['id']}/passport", headers=H("asr@cb")).status_code == 200
    assert c.get("/audit", headers=H("admin@platform")).json()

def test_ui_and_lists(c):
    b, aid, cr = setup_app(c)
    assert "GreenBuild" in c.get("/ui").text
    assert len(c.get("/buildings", headers=H("own@abc")).json()) == 1
    assert c.get("/applications", headers=H("own@abc")).json()[0]["id"] == aid
    d = c.get(f"/applications/{aid}", headers=H("own@abc")).json()
    assert len(d["credits"]) == 5

def test_draft_edit(c):
    a = H("admin@platform"); fw = dict(FW, version="2.0")
    v2 = c.post("/frameworks", json=fw, headers=a).json()["version_id"]
    cid = c.get(f"/framework-versions/{v2}", headers=a).json()["credits"][1]["id"]
    assert c.put(f"/framework-versions/{v2}/credits/{cid}", json={"max_points": 25}, headers=a).status_code == 200
    assert c.get(f"/framework-versions/{v2}", headers=a).json()["credits"][1]["max_points"] == 25

def test_real_auth(c, monkeypatch):
    a = H("admin@platform")
    org = c.post("/orgs", json={"name": "Pw Org"}, headers=a).json()["id"]
    c.post("/users", json={"email": "pw@x", "role": "owner", "org_id": org, "password": "s3cret!"}, headers=a)
    monkeypatch.delenv("ALLOW_DEV_HEADER")
    assert c.get("/buildings", headers=H("pw@x")).status_code == 401      # header no longer trusted
    assert c.post("/login", json={"email": "pw@x", "password": "bad"}).status_code == 401
    tok = c.post("/login", json={"email": "pw@x", "password": "s3cret!"}).json()["token"]
    assert c.get("/buildings", headers={"Authorization": "Bearer " + tok}).status_code == 200
    assert c.get("/buildings", headers={"Authorization": "Bearer " + tok + "x"}).status_code == 401

from app import calculators as K

def test_calculator_math():
    assert K.eui(500000, 10000)[0] == 50
    assert K.water_reuse(40, 100)[0] == 40
    assert K.waste_diversion(10, 20, 10, 100)[0] == 40
    assert K.green_cover(150, 1000)[0] == 15
    with pytest.raises(K.CalcError): K.eui(1, 0)
    with pytest.raises(K.CalcError): K.waste_diversion(80, 30, 0, 100)  # diverted > total
    r = K.carbon_report(1000, 100, 200)
    assert r["gross_tco2e"] == 1000 and r["offsets_tco2e"] == 200 and r["net_after_offsets_tco2e"] == 800
    e = K.embodied_carbon([{"name": "concrete", "quantity": 1000, "factor_kg_per_unit": 300, "stage": "A1-A3"},
                           {"name": "steel", "quantity": 100, "factor_kg_per_unit": 2000, "stage": "A4"}])
    assert e["by_stage_tco2e"] == {"A1-A3": 300.0, "A4": 200.0}

def test_calc_endpoints(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); a = H("admin@platform")
    r = c.post("/calculations", json=dict(building_id=b["id"], indicator="eui", inputs=dict(annual_kwh=500000, area_m2=10000), basis="measured", period="FY25"), headers=o).json()
    assert r["value"] == 50 and r["basis"] == "measured"
    assert c.post("/calculations", json=dict(building_id=b["id"], indicator="eui", inputs=dict(annual_kwh=1, area_m2=0)), headers=o).status_code == 422
    ef = c.post("/emission-factors", json=dict(activity="grid", unit="kWh", kg_co2e_per_unit=0.7, source="test-sample", version="s1", year=2025), headers=a).json()["id"]
    assert c.post("/emission-factors", json=dict(activity="x", unit="kWh", kg_co2e_per_unit=1, source="s", version="1", year=1), headers=o).status_code == 403
    rep = c.post("/carbon/operational", json=dict(building_id=b["id"], lines=[dict(factor_id=ef, quantity=1000000, scope=2)], offsets_tco2e=100), headers=o).json()
    assert round(rep["gross_tco2e"]) == 700 and rep["offsets_tco2e"] == 100 and rep["gross_tco2e"] != rep["net_after_offsets_tco2e"]
    assert len(c.get(f"/buildings/{b['id']}/calculations", headers=o).json()) == 2

def test_embodied_and_inspection(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb")
    r = c.post("/carbon/embodied", json=dict(building_id=b["id"], materials=[dict(name="concrete", quantity=1000, factor_kg_per_unit=300)]), headers=o).json()
    assert r["total_tco2e"] == 300
    ins = c.post("/inspections", json=dict(building_id=b["id"], notes="Slab pour", lat=19.07, lon=72.87, photo_content="img"), headers=asr).json()
    assert ins["photo_sha256"]
    nc = c.post("/non-conformances", json=dict(inspection_id=ins["id"], credit_code="MT-001", description="Wrong material", responsible="Contractor X", due="2027-01-31"), headers=asr).json()
    assert nc["code"] == "NC-00001"
    assert c.post(f"/non-conformances/{nc['id']}/close", json={"closure_evidence": "p"}, headers=asr).status_code == 409  # no action yet
    assert c.post(f"/non-conformances/{nc['id']}/action", json={"corrective_action": "Replaced"}, headers=o).status_code == 200
    assert c.post(f"/non-conformances/{nc['id']}/action", json={"corrective_action": "again"}, headers=o).status_code == 409
    assert c.post(f"/non-conformances/{nc['id']}/close", json={"closure_evidence": "photo2"}, headers=asr).json()["status"] == "Verified closed"
    assert c.get(f"/buildings/{b['id']}/non-conformances", headers=o).json()[0]["status"] == "Verified closed"

def test_energy_baseline():
    # 1000 kWh baseline; 60% scales with area (area +50%), 20% with occupancy (-10%), 20% fixed
    r = K.energy_savings(1000, 1000, [dict(name="area", baseline=100, reporting=150, weight=0.6),
                                      dict(name="occupancy", baseline=100, reporting=90, weight=0.2)])
    assert round(r["adjusted_baseline_kwh"], 3) == 1280.0   # 1000*(1+0.6*0.5+0.2*-0.1)
    assert round(r["savings_kwh"], 3) == 280.0 and round(r["fixed_load_share"], 3) == 0.2
    assert K.energy_savings(1000, 1100)["savings_kwh"] == -100  # negative savings = worse than baseline
    with pytest.raises(K.CalcError): K.energy_savings(1000, 900, [dict(name="a", baseline=1, reporting=1, weight=0.7), dict(name="b", baseline=1, reporting=1, weight=0.5)])
    with pytest.raises(K.CalcError): K.energy_savings(0, 900)

def test_energy_endpoint(c):
    b, aid, cr = setup_app(c); o = H("own@abc")
    body = dict(building_id=b["id"], baseline_year="FY24", reporting_year="FY25", baseline_kwh=500000, actual_kwh=450000, drivers=[dict(name="area", baseline=10000, reporting=10000, weight=0.5)])
    r = c.post("/energy/savings", json=body, headers=o).json()
    assert r["savings_kwh"] == 50000 and "estimated" in r["status"]
    assert c.post("/energy/savings", json=dict(body, reporting_year="FY24"), headers=o).status_code == 422
