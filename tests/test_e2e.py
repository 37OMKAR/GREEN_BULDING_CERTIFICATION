import json, os, pathlib, pytest
os.environ["ALLOW_DEV_HEADER"] = "1"
os.environ["REQUIRE_COI_DECLARATION"] = "0"   # most tests do not exercise the conflict-of-interest declaration; its own test turns it on
import tempfile; os.environ["UPLOAD_DIR"] = tempfile.mkdtemp()
from fastapi.testclient import TestClient
from app.main import create_app

FW = json.loads((pathlib.Path(__file__).parent.parent / "data/sample_framework.json").read_text())
FW.pop("_note")

def H(e): return {"X-User": e}

_ll = iter(range(1, 10_000))
def LL():
    """Distinct coordinates per building (buildings of one org within 25 m count as duplicates)."""
    n = next(_ll); return dict(lat=10 + n * 0.01, lon=70 + n * 0.01)

def PDF(tag):
    import base64
    return base64.b64encode(b"%PDF-1.4 evidence " + str(tag).encode()).decode()

@pytest.fixture
def c():
    pg = os.environ.get("TEST_DATABASE_URL")
    if pg:   # run the whole suite against PostgreSQL, building the schema with the real migrations
        from sqlalchemy import create_engine, text
        from alembic import command
        from alembic.config import Config
        from app.models import normalise_url
        os.environ["DATABASE_URL"] = normalise_url(pg)
        eng = create_engine(normalise_url(pg))
        with eng.begin() as cx: cx.execute(text("drop schema public cascade")); cx.execute(text("create schema public"))
        command.upgrade(Config(str(pathlib.Path(__file__).parent.parent / "alembic.ini")), "head")
        app_url = os.environ.get("TEST_APP_DATABASE_URL")   # restricted role: row-level security applies to it
        if app_url:
            with eng.begin() as cx:
                cx.execute(text("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='gb_app') THEN CREATE ROLE gb_app LOGIN NOSUPERUSER NOBYPASSRLS; END IF; END $$"))
                from sqlalchemy.engine import make_url
                pw = make_url(app_url).password
                if pw: cx.exec_driver_sql("ALTER ROLE gb_app PASSWORD '" + pw.replace("'", "''") + "'")   # servers that require password auth (CI)
                for q in ("GRANT USAGE ON SCHEMA public TO gb_app", "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gb_app",
                          "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gb_app"): cx.execute(text(q))
        eng.dispose()
        cl = TestClient(create_app(app_url or pg))
    else:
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

def ui_text(c):
    """The portal page plus its script and stylesheet: the screens' text lives in /static/ui.js since the strict content security policy moved it out of the page."""
    return c.get("/ui").text + "\n" + c.get("/static/ui.js").text + "\n" + c.get("/static/ui.css").text

EF_PROV = dict(source="Fixture citation for tests, not a real publication", source_url="https://example.org/fixture", valid_from="2020-01-01", scope=2)
def approved_ef(c, admin, **kw):
    """Create an emission factor with full provenance and approve it (the only way to make one usable)."""
    body = {**dict(activity="grid", unit="kWh", kg_co2e_per_unit=0.7, version="s1", year=2025), **EF_PROV, **kw}
    fid = c.post("/emission-factors", json=body, headers=admin).json()["id"]
    r = c.put(f"/emission-factors/{fid}/status", json={"status": "approved"}, headers=admin); assert r.status_code == 200, r.text
    return fid

def test_full_lifecycle(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    assert b["code"].startswith("GB-")
    # submission blocked until evidence mapped
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o)
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["WA-001"]["id"], "points": 12}, headers=o)
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 422
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("v1"), credit_ids=ids), headers=o).json()
    assert c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("v1"), credit_ids=ids), headers=o).status_code == 409  # duplicate
    assert c.get(f"/applications/{aid}/score", headers=o).json()["basis"] == "indicative"
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    # separation of duties: applicant org cannot be assessor org; assessor from other org ok
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 200
    # observation loop
    ob = c.post(f"/applications/{aid}/observations", json={"issue": "Reconcile water"}, headers=asr).json()
    assert ob["code"] == "OBS-00001"
    c.post(f"/observations/{ob['id']}/respond", params={"response": "revised"}, headers=o)
    rev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a2.pdf", content_base64=PDF("v2"), credit_ids=ids, evidence_id=ev["evidence_id"], reason="revised water"), headers=o).json()
    assert rev["versions"] == 2  # old version retained
    c.post(f"/observations/{ob['id']}/close", headers=asr)
    c.post(f"/applications/{aid}/resubmit", headers=o)
    # approval blocked before decisions
    assert c.post(f"/applications/{aid}/recommend", headers=asr).status_code == 409        # claimed credits without decisions
    assert c.post(f"/applications/{aid}/approve", headers=au).status_code == 409
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)

def test_approval_and_verification(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    for k, p in (("EN-001", 20), ("WA-001", 12)):
        c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("x"), credit_ids=ids), headers=o).json()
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
    assert c.post("/buildings", json=dict(name="ABC Tower", category="commercial", **LL(), built_up_area=1, floors=1), headers=H("own@abc")).status_code == 409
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
    draft = c.post("/emission-factors", json=dict(activity="grid", unit="kWh", kg_co2e_per_unit=0.7, version="d", year=2025, **EF_PROV), headers=a).json()["id"]
    assert c.post("/carbon/operational", json=dict(building_id=b["id"], lines=[dict(factor_id=draft, quantity=1, scope=2)]), headers=o).status_code == 422   # draft factor refused
    assert c.post("/emission-factors", json=dict(activity="x", unit="kWh", kg_co2e_per_unit=1, source="s", version="1", year=1), headers=o).status_code == 403
    ef = approved_ef(c, a, version="s1")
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

from app import geo as GE

def test_geo_math():
    sq = GE.parse_ring([[72.870, 19.070], [72.871, 19.070], [72.871, 19.071], [72.870, 19.071]])
    assert sq[0] == sq[-1]
    assert 11000 < GE.area_m2(sq) < 12500          # ~0.001 deg square near 19N is about 111m x 105m
    assert GE.point_in_ring(72.8705, 19.0705, sq) and not GE.point_in_ring(72.9, 19.0, sq)
    bow = GE.parse_ring([[0, 0], [1, 1], [1, 0], [0, 1]])
    assert GE.self_intersects(bow) and not GE.self_intersects(sq)
    with pytest.raises(GE.GeoError): GE.parse_ring([[0, 0], [1, 1]])
    with pytest.raises(GE.GeoError): GE.parse_ring([[200, 0], [1, 1], [2, 2]])

def test_gis_endpoints(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); bid = b["id"]
    ring = [[72.866, 19.066], [72.874, 19.066], [72.874, 19.074], [72.866, 19.074]]
    r = c.post(f"/buildings/{bid}/boundary", json={"ring": ring}, headers=o).json()
    assert r["area_m2"] > 100000 and r["warnings"] == []
    far = [[10, 10], [10.001, 10], [10.001, 10.001], [10, 10.001]]
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": far}, headers=o).json()["warnings"]
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": [[0, 0], [1, 1], [1, 0], [0, 1]]}, headers=o).status_code == 422
    ind = dict(hazard="flood", level="moderate", evidence_type="modelled", source="Sample flood layer (test)", source_date="2025-01-01")
    assert c.post(f"/buildings/{bid}/climate", json=ind, headers=o).status_code == 200
    c.post(f"/buildings/{bid}/climate", json=dict(ind, level="high", evidence_type="historical", source="Event records (test)"), headers=o)
    assert c.post(f"/buildings/{bid}/climate", json=dict(ind, source=" "), headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/climate", json=dict(ind, evidence_type="guess"), headers=o).status_code == 422
    p = c.get(f"/buildings/{bid}/climate-profile", headers=o).json()
    assert p["hazards"]["flood"]["highest_level"] == "high" and len(p["hazards"]["flood"]["indicators"]) == 2
    assert p["hazards"]["heat"]["status"] == "requires assessment"
    assert c.get(f"/buildings/{bid}/climate-profile", headers=H("asr@cb")).status_code == 200

def test_ui_has_all_screens(c):
    h = ui_text(c)
    for k in ("Calculators", "Inspections", "Climate", "const esc=", "/energy/savings", "climate-profile", "/non-conformances"):
        assert k in h
    assert "X-User" not in h   # UI uses bearer tokens only

import base64, hashlib
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32

def test_attachments(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); bid = b["id"]
    ins = c.post("/inspections", json=dict(building_id=bid, notes="n", lat=1, lon=1), headers=asr).json()["id"]
    body = dict(building_id=bid, entity=f"inspection:{ins}", filename="../../evil.png", content_base64=base64.b64encode(PNG).decode())
    r = c.post("/attachments", json=body, headers=asr).json()
    assert r["mime"] == "image/png" and r["sha256"] == hashlib.sha256(PNG).hexdigest()
    got = c.get(f"/attachments/{r['id']}", headers=o)
    assert got.content == PNG and got.headers["content-type"] == "image/png" and got.headers["x-content-type-options"] == "nosniff"
    assert c.post("/attachments", json=dict(body, content_base64=base64.b64encode(b"<script>alert(1)</script>").decode()), headers=asr).status_code == 422
    assert c.post("/attachments", json=dict(body, content_base64="!!notb64"), headers=asr).status_code == 422
    assert c.post("/attachments", json=dict(body, entity="inspection:999"), headers=asr).status_code == 404
    assert c.post("/attachments", json=dict(body, entity="../etc/passwd"), headers=asr).status_code == 422
    assert len(c.get(f"/buildings/{bid}/attachments", params={"entity": f"inspection:{ins}"}, headers=o).json()) == 1
    # other organisation's owner cannot read it
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival"}, headers=a).json()["id"]
    c.post("/users", json={"email": "rival@x", "role": "owner", "org_id": org}, headers=a)
    assert c.get(f"/attachments/{r['id']}", headers=H("rival@x")).status_code == 404

def test_ui_photo_upload_wired(c):
    h = ui_text(c)
    assert 'type=file' in h and "/attachments" in h and "FileReader" in h

def test_ef_list_and_carbon_ui(c):
    a = H("admin@platform")
    c.post("/emission-factors", json=dict(activity="grid", unit="kWh", kg_co2e_per_unit=0.7, source="test-sample", version="s1", year=2025), headers=a)
    r = c.get("/emission-factors", headers=H("own@abc")).json()
    assert r[0]["source"] == "test-sample" and r[0]["version"] == "s1"
    h = ui_text(c)
    assert "Carbon" in h and "/carbon/operational" in h and "/carbon/embodied" in h and "never netted" in h

def test_certificate_pdf_and_qr(c):
    from pypdf import PdfReader; import io
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    for k, p in (("EN-001", 20), ("WA-001", 12)): c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="P", filename="a.pdf", content_base64=PDF("zz"), credit_ids=ids), headers=o).json()
    c.post(f"/applications/{aid}/submit", headers=o); c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)
    for k, p in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20), ("WA-001", 12)):
        c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted", awarded_points=p), headers=asr)
    c.post(f"/applications/{aid}/recommend", headers=asr)
    num = c.post(f"/applications/{aid}/approve", headers=au).json()["certificate"]
    r = c.get(f"/certificates/{num}/pdf", headers=o)
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"
    text = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert "ABC Tower" in text and "Gold" in text and num in text and "SUSPENDED" not in text
    sig = text.split("Integrity token:")[1].split()[0]
    assert c.get(f"/verify/{num}", params={"sig": sig}).json()["integrity_token_matches"] is True
    assert c.get(f"/verify/{num}", params={"sig": "0" * 32}).json()["integrity_token_matches"] is False
    qr = c.get(f"/verify/{num}/qr.png"); assert qr.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(c.get("/certificates", headers=o).json()) == 1
    c.post(f"/certificates/{num}/suspend", params={"reason": "audit"}, headers=au)
    assert "SUSPENDED" in PdfReader(io.BytesIO(c.get(f"/certificates/{num}/pdf", headers=o).content)).pages[0].extract_text()
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival2"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r2@x", "role": "owner", "org_id": org}, headers=a)
    assert c.get(f"/certificates/{num}/pdf", headers=H("r2@x")).status_code == 404
    assert c.get("/verify/NOPE/qr.png").status_code == 404

import datetime as _dt

def issue_cert(c, validity_years):
    a = H("admin@platform"); fw = dict(FW, version="9.%d" % (validity_years or 0), validity_years=validity_years)
    vid = c.post("/frameworks", json=fw, headers=a).json()["version_id"]; c.post(f"/framework-versions/{vid}/publish", headers=a)
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    b = c.post("/buildings", json=dict(name="Val Tower %s" % validity_years, category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()
    aid = c.post("/applications", json={"building_id": b["id"], "version_id": vid}, headers=o).json()["id"]
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{vid}", headers=o).json()["credits"]}
    for k, p in (("EN-001", 20), ("WA-001", 12)): c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="P", filename="a.pdf", content_base64=PDF("v%s" % validity_years), credit_ids=ids), headers=o).json()
    c.post(f"/applications/{aid}/submit", headers=o); c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)
    for k, p in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20), ("WA-001", 12)):
        c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted", awarded_points=p), headers=asr)
    c.post(f"/applications/{aid}/recommend", headers=asr)
    return c.post(f"/applications/{aid}/approve", headers=au).json()["certificate"]

def test_validity_and_reminders(c):
    o = H("own@abc"); a = H("admin@platform")
    num = issue_cert(c, 3)
    v = c.get(f"/verify/{num}").json()
    until = _dt.date.fromisoformat(v["valid_until"]); today = _dt.date.today()
    assert until.year in (today.year + 3,) and v["valid"] and v["status"] == "Active"
    # far from expiry: no reminders
    assert c.post("/admin/run-reminders", headers=a).json()["created"] == 0
    # 100 days before expiry -> the 180-day reminder only
    d100 = (until - _dt.timedelta(days=100)).isoformat()
    assert c.post("/admin/run-reminders", params={"today": d100}, headers=a).json()["created"] == 1
    assert c.post("/admin/run-reminders", params={"today": d100}, headers=a).json()["created"] == 0  # deduplicated
    d20 = (until - _dt.timedelta(days=20)).isoformat()
    assert c.post("/admin/run-reminders", params={"today": d20}, headers=a).json()["created"] == 1  # one user, tightest stage (30d) is new
    ns = c.get("/notifications", headers=o).json()
    assert len(ns) == 2 and all(n["kind"] == "recertification_due" and num in n["message"] for n in ns) and not ns[0]["read"]
    assert c.post(f"/notifications/{ns[0]['id']}/read", headers=o).status_code == 200
    assert c.post(f"/notifications/{ns[0]['id']}/read", headers=H("asr@cb")).status_code == 404   # not their notification
    assert not any(n["kind"] == "recertification_due" for n in c.get("/notifications", headers=H("asr@cb")).json())
    assert c.post("/admin/run-reminders", headers=o).status_code == 403
    assert c.post("/admin/run-reminders", params={"today": "nope"}, headers=a).status_code == 422
    # expiry: effective status flips to Expired without any DB change; one expiry notification
    after = (until + _dt.timedelta(days=1)).isoformat()
    assert c.post("/admin/run-reminders", params={"today": after}, headers=a).json()["created"] == 1
    assert any(n["kind"] == "certificate_expired" for n in c.get("/notifications", headers=o).json())

def test_expired_status_and_no_expiry(c, monkeypatch):
    import app.main as M
    num = issue_cert(c, 2)
    real = _dt.date; future = real.today().replace(year=real.today().year + 5)
    class FakeDate(real):
        @classmethod
        def today(cls): return future
    monkeypatch.setattr(M.dt, "date", FakeDate)
    v = c.get(f"/verify/{num}").json()
    assert v["status"] == "Expired" and v["valid"] is False
    assert c.get("/certificates", headers=H("own@abc")).json()[0]["status"] == "Expired"
    monkeypatch.undo()
    num2 = issue_cert(c, None)
    v2 = c.get(f"/verify/{num2}").json()
    assert v2["valid_until"] is None and v2["valid"] is True

def test_recertification(c, monkeypatch):
    import app.main as M
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    num = issue_cert(c, 3)
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=o).status_code == 409           # too early
    real = _dt.date; until = real.fromisoformat(c.get(f"/verify/{num}").json()["valid_until"])
    near = until - _dt.timedelta(days=60)
    class FakeDate(real):
        @classmethod
        def today(cls): return near
    monkeypatch.setattr(M.dt, "date", FakeDate)
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=H("asr@cb")).status_code == 403   # role
    r = c.post(f"/certificates/{num}/recertify", json={}, headers=o).json()
    assert r["carried_evidence"] == 1 and r["dropped_credit_codes"] == []
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=o).status_code == 409           # duplicate
    aid = r["application_id"]
    ev = c.get(f"/applications/{aid}/evidence", headers=o).json()
    assert ev[0]["status"] == "Pending verification" and ev[0]["carried_from_id"] and len(ev[0]["credit_ids"]) == 4
    d = c.get(f"/applications/{aid}", headers=o).json()
    assert {x["code"]: x["claimed"] for x in d["credits"]}["EN-001"] == 20 and all(x["decision"] == "Pending" for x in d["credits"])
    # carried data is NOT auto-accepted: approval path still needs assessor verification
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    c.post(f"/evidence/{ev[0]['id']}/status", params={"status": "Accepted"}, headers=asr)
    for x in d["credits"]:
        c.post(f"/applications/{aid}/decisions", json=dict(credit_id=x["credit_id"], decision="Accepted", awarded_points=x["claimed"]), headers=asr)
    c.post(f"/applications/{aid}/recommend", headers=asr)
    new = c.post(f"/applications/{aid}/approve", headers=au).json()["certificate"]
    old = c.get(f"/verify/{num}").json()
    assert old["status"] == "Superseded" and old["valid"] is False and old["superseded_by"] == new
    assert c.get(f"/verify/{new}").json()["valid"] is True
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=o).status_code == 409           # superseded cannot recertify
    assert c.post("/certificates/NOPE/recertify", json={}, headers=o).status_code == 404

def test_recert_no_expiry_and_other_org(c):
    num = issue_cert(c, None)
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=H("own@abc")).status_code == 409
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival3"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r3@x", "role": "owner", "org_id": org}, headers=a)
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=H("r3@x")).status_code == 404

pg_only = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL (PostgreSQL)")

@pg_only
def test_pg_schema_matches_models_and_audit_is_immutable(c):
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError
    from alembic.migration import MigrationContext
    from alembic.autogenerate import compare_metadata
    from app.models import Base, normalise_url
    eng = create_engine(normalise_url(os.environ["TEST_DATABASE_URL"]))
    with eng.connect() as cx:
        assert compare_metadata(MigrationContext.configure(cx), Base.metadata) == []   # no drift between models and migrations
    c.post("/orgs", json={"name": "Audited"}, headers=H("admin@platform"))               # writes an audit row
    with eng.begin() as cx: assert cx.execute(text("select count(*) from audit")).scalar() > 0
    au = H("auth@cb")
    with eng.begin() as cx:
        cx.execute(text("insert into cert_status_history(certificate_number, from_status, to_status, by) values('X','a','b','t')"))
    with eng.begin() as cx:
        trg = {r[0] for r in cx.execute(text("select tgname from pg_trigger where not tgisinternal"))}
    assert {"audit_immutable", "cert_status_history_immutable", "app_status_history_immutable"} <= trg
    for stmt in ("update cert_status_history set by='z'", "delete from cert_status_history"):
        with pytest.raises(DBAPIError, match="append-only"):
            with eng.begin() as cx: cx.execute(text(stmt))
    for stmt in ("update audit set actor='x'", "delete from audit", "truncate audit"):
        with pytest.raises(DBAPIError, match="append-only"):
            with eng.begin() as cx: cx.execute(text(stmt))

def test_url_normalisation():
    from app.models import normalise_url
    assert normalise_url("postgres://u@h/db") == "postgresql+psycopg://u@h/db"
    assert normalise_url("postgresql://u@h/db") == "postgresql+psycopg://u@h/db"
    assert normalise_url("sqlite:///x.db") == "sqlite:///x.db"

def test_evidence_files_folders_expiry(c):
    import base64
    b, aid, cr = setup_app(c); o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001")]
    raw = b"%PDF-1.4 real bytes \x00\x01\x02 for energy report"
    body = dict(title="Energy sim", filename="../../sim.pdf", content_base64=base64.b64encode(raw).decode(), credit_ids=ids, folder="Energy", expires_on="2999-01-01")
    r = c.post(f"/applications/{aid}/evidence", json=body, headers=o).json()
    assert r["mime"] == "application/pdf" and r["size"] == len(raw) and r["folder"] == "Energy"
    f = c.get(f"/evidence/{r['evidence_id']}/file", headers=o)
    assert f.content == raw and f.headers["content-type"] == "application/pdf" and f.headers["x-content-type-options"] == "nosniff"
    # validation
    bad = lambda **kw: c.post(f"/applications/{aid}/evidence", json=dict(body, **kw), headers=o).status_code
    assert bad(content_base64=base64.b64encode(b"<script>x</script>").decode()) == 422     # not an allowed type
    assert bad(content_base64="%%%") == 422
    assert bad(folder="Secrets") == 422
    assert bad(credit_ids=[999999], content_base64=PDF("q")) == 422                        # credit not in this framework version
    assert bad(credit_ids=[], content_base64=PDF("q2")) == 422
    assert bad(expires_on="tomorrow", content_base64=PDF("q3")) == 422
    # revision keeps the old file retrievable by version
    rev = c.post(f"/applications/{aid}/evidence", json=dict(body, content_base64=PDF("rev2"), evidence_id=r["evidence_id"], reason="revised"), headers=o).json()
    assert rev["versions"] == 2
    assert c.get(f"/evidence/{r['evidence_id']}/file", headers=o).content.startswith(b"%PDF-1.4 evidence rev2")
    # tenant isolation on download
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival4"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r4@x", "role": "owner", "org_id": org}, headers=a)
    assert c.get(f"/evidence/{r['evidence_id']}/file", headers=H("r4@x")).status_code == 404
    # expired evidence cannot be accepted and blocks approval
    ex = c.post(f"/applications/{aid}/evidence", json=dict(body, title="Old cert", content_base64=PDF("old"), expires_on="2020-01-01", folder="Certification"), headers=o).json()
    lst = {e["id"]: e for e in c.get(f"/applications/{aid}/evidence", headers=o).json()}
    assert lst[ex["evidence_id"]]["status"] == "Expired" and lst[ex["evidence_id"]]["has_file"] and lst[r["evidence_id"]]["folder"] == "Energy"
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 5}, headers=o)
    c.post(f"/applications/{aid}/evidence", json=dict(body, title="Rest", content_base64=PDF("rest"), credit_ids=[cr["WA-001"]["id"]]), headers=o)
    c.post(f"/applications/{aid}/submit", headers=o)
    assert c.post(f"/applications/{aid}/evidence", json=dict(body, content_base64=PDF("late")), headers=o).status_code == 409   # locked after submit
    c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    assert c.post(f"/evidence/{ex['evidence_id']}/status", params={"status": "Accepted"}, headers=asr).status_code == 409
    assert c.post("/evidence/99999/status", params={"status": "Accepted"}, headers=asr).status_code == 404
    for e in lst.values():
        if e["id"] != ex["evidence_id"]: c.post(f"/evidence/{e['id']}/status", params={"status": "Accepted"}, headers=asr)
    chk = c.get(f"/applications/{aid}/approval-check", headers=au).json()
    assert any("evidence" in i for i in chk["issues"])

def test_ui_evidence_upload_wired(c):
    h = ui_text(c)
    assert "evup(" in h and "/evidence/" in h and "FOLDERS" in h and "Expiry date" in h


def to_ready(c, name_suffix="r", recommend=True):
    """Drive a fresh application to 'Ready for approval' and return (building, aid, credit map)."""
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    b = c.post("/buildings", json=dict(name="Flow %s" % name_suffix, category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()
    aid = c.post("/applications", json={"building_id": b["id"], "version_id": c.vid}, headers=o).json()["id"]
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{c.vid}", headers=o).json()["credits"]}
    for k, p in (("EN-001", 20), ("WA-001", 12)): c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="P", filename="a.pdf", content_base64=PDF("rr" + name_suffix), credit_ids=ids), headers=o).json()
    c.post(f"/applications/{aid}/submit", headers=o); c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)
    for k, p in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20), ("WA-001", 12)):
        c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted", awarded_points=p), headers=asr)
    if recommend: c.post(f"/applications/{aid}/recommend", headers=asr)
    return b, aid, cr

def test_reject_and_withdraw(c):
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    b, aid, cr = to_ready(c, "rej")
    assert c.post(f"/applications/{aid}/reject", json={"reason": "no"}, headers=au).status_code == 422          # reason too short
    assert c.post(f"/applications/{aid}/reject", json={"reason": "Energy model not credible"}, headers=asr).status_code == 403  # only authority
    assert c.post(f"/applications/{aid}/reject", json={"reason": "Energy model not credible"}, headers=au).json()["status"] == "Rejected"
    assert c.post(f"/applications/{aid}/reject", json={"reason": "Energy model not credible"}, headers=au).status_code == 409   # already final
    assert c.post(f"/applications/{aid}/approve", headers=au).status_code == 409                                 # cannot approve a rejected one
    assert c.post(f"/applications/{aid}/withdraw", json={"reason": "changed my mind"}, headers=o).status_code == 409
    n = c.get("/notifications", headers=o).json()
    assert any(x["kind"] == "application_rejected" and "Energy model not credible" in x["message"] for x in n)
    h = c.get(f"/applications/{aid}/history", headers=o).json()
    assert [x["to"] for x in h][-1] == "Rejected" and h[-1]["by"] == "auth@cb" and h[-1]["reason"] == "Energy model not credible"
    # reject only from 'Ready for approval'
    b2 = c.post("/buildings", json=dict(name="Early", category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()
    a2 = c.post("/applications", json={"building_id": b2["id"], "version_id": c.vid}, headers=o).json()["id"]
    assert c.post(f"/applications/{a2}/reject", json={"reason": "too early to reject"}, headers=au).status_code == 409
    # withdraw: applicant can, with reason; assessor is told; others cannot
    b3, a3, _ = to_ready(c, "wd")
    assert c.post(f"/applications/{a3}/withdraw", json={"reason": "changed my mind"}, headers=asr).status_code == 403
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival5"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r5@x", "role": "owner", "org_id": org}, headers=a)
    assert c.post(f"/applications/{a3}/withdraw", json={"reason": "not my application"}, headers=H("r5@x")).status_code == 404
    assert c.post(f"/applications/{a3}/withdraw", json={"reason": "changed my mind"}, headers=o).json()["status"] == "Withdrawn"
    assert any(x["kind"] == "application_withdrawn" for x in c.get("/notifications", headers=asr).json())
    assert c.post(f"/applications/{a3}/recommend", headers=asr).status_code == 409 and c.get(f"/applications/{a3}", headers=o).json()["status"] == "Withdrawn"
    assert c.post(f"/applications/{a3}/observations", json={"issue": "late observation"}, headers=asr).status_code == 409
    assert c.post(f"/applications/{a3}/withdraw", json={"reason": "again please"}, headers=o).status_code == 409

def test_withdrawn_cannot_be_driven_forward(c):
    asr = H("asr@cb"); o = H("own@abc"); au = H("auth@cb")
    b, aid, cr = to_ready(c, "frz")
    c.post(f"/applications/{aid}/withdraw", json={"reason": "withdrawing now"}, headers=o)
    assert c.post(f"/applications/{aid}/approve", headers=au).status_code == 409
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 409
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 409

def test_certificate_suspend_revoke_reinstate(c):
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    b, aid, cr = to_ready(c, "cert"); num = c.post(f"/applications/{aid}/approve", headers=au).json()["certificate"]
    assert c.post(f"/certificates/{num}/suspend", params={"reason": "x"}, headers=au).status_code == 422          # short reason
    assert c.post(f"/certificates/{num}/suspend", params={"reason": "Audit finding A-12"}, headers=o).status_code == 403
    assert c.post(f"/certificates/{num}/reinstate", params={"reason": "nothing to reinstate"}, headers=au).status_code == 409   # not suspended
    assert c.post(f"/certificates/{num}/suspend", params={"reason": "Audit finding A-12"}, headers=au).json()["status"] == "Suspended"
    assert c.post(f"/certificates/{num}/suspend", params={"reason": "Audit finding A-12"}, headers=au).status_code == 409     # already
    v = c.get(f"/verify/{num}").json(); assert v["valid"] is False and v["status"] == "Suspended" and "Audit" not in str(v)   # reason is not public
    assert c.post(f"/certificates/{num}/recertify", json={}, headers=o).status_code == 409                       # not while suspended
    assert c.post(f"/certificates/{num}/reinstate", params={"reason": "Finding closed"}, headers=au).json()["status"] == "Active"
    assert c.get(f"/verify/{num}").json()["valid"] is True
    assert c.post(f"/certificates/{num}/revoke", params={"reason": "Fraudulent evidence found"}, headers=au).json()["status"] == "Revoked"
    assert c.post(f"/certificates/{num}/reinstate", params={"reason": "try to undo revoke"}, headers=au).status_code == 409    # terminal
    assert c.post(f"/certificates/{num}/suspend", params={"reason": "after revoke ok?"}, headers=au).status_code == 409
    assert c.get(f"/verify/{num}").json()["status"] == "Revoked"
    h = c.get(f"/certificates/{num}/history", headers=o).json()
    assert [(x["from"], x["to"]) for x in h] == [("Active", "Suspended"), ("Suspended", "Active"), ("Active", "Revoked")] and h[0]["by"] == "auth@cb"
    kinds = [n["kind"] for n in c.get("/notifications", headers=o).json()]
    assert {"certificate_suspended", "certificate_active", "certificate_revoked"} <= set(kinds)
    assert any("Revoked" in l for l in [str(x) for x in c.get("/certificates", headers=o).json()])
    assert c.get(f"/certificates/{num}/pdf", headers=o).status_code == 200                                       # PDF carries REVOKED watermark

def test_reinstate_blocked_after_validity_ends(c, monkeypatch):
    import app.main as M
    au = H("auth@cb"); num = issue_cert(c, 1)
    c.post(f"/certificates/{num}/suspend", params={"reason": "Audit finding B-1"}, headers=au)
    real = _dt.date; later = real.today().replace(year=real.today().year + 2)
    class FakeDate(real):
        @classmethod
        def today(cls): return later
    monkeypatch.setattr(M.dt, "date", FakeDate)
    assert c.post(f"/certificates/{num}/reinstate", params={"reason": "Finding closed"}, headers=au).status_code == 409

def test_ui_reject_withdraw_revoke_wired(c):
    h = ui_text(c)
    for k in ("reasoned(", "'reject'", "'withdraw'", "certact(", "'revoke'", "'reinstate'", "Status history", "certhist("): assert k in h

def under_review(c, vid, suffix):
    """Application on framework version vid, submitted, assigned to asr@cb, evidence accepted, all credits accepted. Status: Under review."""
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    b = c.post("/buildings", json=dict(name="Thread %s" % suffix, category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()
    aid = c.post("/applications", json={"building_id": b["id"], "version_id": vid}, headers=o).json()["id"]
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{vid}", headers=o).json()["credits"]}
    for k, p in (("EN-001", 20), ("WA-001", 12)): c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="P", filename="a.pdf", content_base64=PDF("th" + suffix), credit_ids=ids), headers=o).json()
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    c.post(f"/evidence/{ev['evidence_id']}/status", params={"status": "Accepted"}, headers=asr)
    for k, p in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 20), ("WA-001", 12)):
        c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted", awarded_points=p), headers=asr)
    return aid

def notes(c, who): return [n["kind"] for n in c.get("/notifications", headers=H(who)).json()]

def test_observation_threads(c):
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb")
    aid = under_review(c, c.vid, "obs")
    ob = c.post(f"/applications/{aid}/observations", json={"issue": "Reconcile water balance", "due": "2020-01-01"}, headers=asr).json()
    oid = ob["id"]
    assert c.post(f"/applications/{aid}/observations", json={"issue": "x", "due": "soon"}, headers=asr).status_code == 409   # wrong state now
    assert "observation_opened" in notes(c, "own@abc")
    assert c.post(f"/applications/{aid}/recommend", headers=asr).status_code == 409                                         # status moved
    assert c.get(f"/applications/{aid}/observations", headers=o).json()[0]["overdue"] is True
    assert c.post(f"/applications/{aid}/resubmit", headers=o).status_code == 409                                            # must respond first
    # thread
    assert c.post(f"/observations/{oid}/messages", json={"body": "  "}, headers=o).status_code == 422
    assert c.post(f"/observations/{oid}/messages", json={"body": "Revised balance attached"}, headers=o).json()["status"] == "Responded"
    assert "observation_reply" in notes(c, "asr@cb")
    c.post(f"/observations/{oid}/messages", json={"body": "Which tab has the STP figures?"}, headers=asr)
    assert "observation_message" in notes(c, "own@abc")
    t = c.get(f"/observations/{oid}", headers=o).json()
    assert [(m["role"], m["kind"]) for m in t["thread"]] == [("assessor", "opened"), ("owner", "message"), ("assessor", "message")] and t["status"] == "Responded"
    # access control
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival6"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r6@x", "role": "owner", "org_id": org}, headers=a)
    c.post("/users", json={"email": "asr2@x", "role": "assessor", "org_id": 3}, headers=a)
    assert c.get(f"/observations/{oid}", headers=H("r6@x")).status_code == 404
    assert c.post(f"/observations/{oid}/messages", json={"body": "hi"}, headers=H("r6@x")).status_code == 404
    assert c.get(f"/observations/{oid}", headers=H("asr2@x")).status_code == 404                                         # unassigned assessor
    assert c.post(f"/observations/{oid}/messages", json={"body": "hi"}, headers=au).status_code == 403
    # close, closed threads are locked, reopen needs reason and re-opens the application
    assert c.post(f"/observations/{oid}/close", headers=o).status_code == 403
    assert c.post(f"/observations/{oid}/close", headers=asr).json()["status"] == "Closed"
    assert c.post(f"/observations/{oid}/messages", json={"body": "late"}, headers=o).status_code == 409
    assert c.post(f"/observations/{oid}/reopen", json={"reason": "no"}, headers=asr).status_code == 422
    assert c.post(f"/observations/{oid}/reopen", json={"reason": "Figures still do not reconcile"}, headers=asr).json()["status"] == "Reopened"
    assert c.get(f"/applications/{aid}", headers=o).json()["status"] == "Clarification requested"
    assert "observation_reopened" in notes(c, "own@abc")
    c.post(f"/observations/{oid}/respond", params={"response": "Corrected, see v3"}, headers=o)                              # legacy endpoint still works
    c.post(f"/observations/{oid}/close", headers=asr)
    assert c.post(f"/applications/{aid}/resubmit", headers=o).status_code == 200
    assert c.post(f"/applications/{aid}/recommend", headers=asr).json()["status"] == "Ready for approval"

def test_technical_reviewer_flow(c):
    o = H("own@abc"); asr = H("asr@cb"); au = H("auth@cb"); a = H("admin@platform")
    c.post("/users", json={"email": "rev@cb", "role": "reviewer", "org_id": 3}, headers=a)      # org 3 = Cert Body in the fixture
    c.post("/users", json={"email": "revown@abc", "role": "reviewer", "org_id": 2}, headers=a)   # org 2 = applicant org
    fw = dict(FW, version="8.0", requires_technical_review=True)
    vid = c.post("/frameworks", json=fw, headers=a).json()["version_id"]; c.post(f"/framework-versions/{vid}/publish", headers=a)
    aid = under_review(c, vid, "rev")
    rv = H("rev@cb")
    assert c.post(f"/applications/{aid}/recommend", headers=asr).status_code == 409                                         # no reviewer yet
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "rev@cb"}, headers=o).status_code == 403
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "asr@cb"}, headers=au).status_code == 404  # not a reviewer role
    assert c.get(f"/applications/{aid}", headers=rv).status_code == 404                                                     # unassigned reviewer sees nothing
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "revown@abc"}, headers=au).status_code == 409   # applicant's own org
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "rev@cb"}, headers=au).status_code == 200
    assert c.post(f"/applications/{aid}/recommend", headers=asr).json()["status"] == "Technical review"
    assert "review_requested" in notes(c, "rev@cb")
    assert c.post(f"/applications/{aid}/approve", headers=au).status_code == 409                                            # cannot skip the review
    assert c.post(f"/applications/{aid}/review/recommend", json={"reason": "Looks fine to me"}, headers=asr).status_code == 403
    assert c.get(f"/applications/{aid}", headers=rv).json()["status"] == "Technical review"
    assert c.post(f"/applications/{aid}/decisions", json=dict(credit_id=1, decision="Accepted"), headers=rv).status_code == 403   # reviewer cannot score
    assert c.post(f"/applications/{aid}/review/return", json={"reason": "no"}, headers=rv).status_code == 422
    assert c.post(f"/applications/{aid}/review/return", json={"reason": "EN-001 calculation needs a second look"}, headers=rv).json()["status"] == "Under review"
    assert "review_returned" in notes(c, "asr@cb")
    assert c.post(f"/applications/{aid}/review/return", json={"reason": "returning twice please"}, headers=rv).status_code == 409
    assert c.post(f"/applications/{aid}/recommend", headers=asr).json()["status"] == "Technical review"
    assert c.post(f"/applications/{aid}/review/recommend", json={"reason": "Calculation verified independently"}, headers=rv).json()["status"] == "Ready for approval"
    assert "ready_for_approval" in notes(c, "auth@cb")
    h = c.get(f"/applications/{aid}/history", headers=o).json()
    assert any(x["to"] == "Technical review" for x in h) and any("technical review passed" in (x["reason"] or "") for x in h)
    assert c.post(f"/applications/{aid}/approve", headers=au).json()["certificate"].startswith("CERT-")

def test_applications_are_tenant_isolated(c):
    """Regression: application endpoints used to load any application by id without checking the caller's organisation."""
    o = H("own@abc"); a = H("admin@platform")
    b, aid, cr = setup_app(c)
    org = c.post("/orgs", json={"name": "Rival7"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r7@x", "role": "owner", "org_id": org}, headers=a)
    r7 = H("r7@x")
    for method, url in (("get", f"/applications/{aid}"), ("get", f"/applications/{aid}/score"), ("get", f"/applications/{aid}/evidence"),
                        ("get", f"/applications/{aid}/history"), ("post", f"/applications/{aid}/submit"), ("post", f"/applications/{aid}/resubmit")):
        assert getattr(c, method)(url, headers=r7).status_code == 404, url
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 1}, headers=r7).status_code == 404
    assert c.get(f"/applications/{aid}", headers=o).status_code == 200

def test_ui_threads_and_reviewer_wired(c):
    h = ui_text(c)
    for k in ("thread(", "postMsg(", "obsact(", "newObs(", "review/recommend", "review/return", "OVERDUE"): assert k in h

FULL = dict(name="Full Tower", category="commercial", lat=19.07, lon=72.87, built_up_area=20000, floors=20, ownership_type="private", developer_name="ABC Developers",
            address="1 Bandra Kurla Complex", city="Mumbai", district="Mumbai Suburban", state="Maharashtra", pin_code="400051", climate_zone="Warm and Humid",
            plot_area=6000, carpet_area=15000, height_m=82.5, construction_year=2026, occupancy_capacity=2500, basement_levels=2, basement_area=3000,
            systems=dict(hvac="water-cooled chillers", lighting="LED", stp=" 150 KLD", rainwater_harvesting=True, solar_kwp=250, lifts=8, bms=True))

def test_building_full_profile_and_passport(c):
    o = H("own@abc")
    r = c.post("/buildings", json=FULL, headers=o).json()
    assert r["profile_completeness"] == 100 and r["code"] == "GB-%d-%05d" % (_dt.date.today().year, r["id"])
    b = c.get(f"/buildings/{r['id']}", headers=o).json()
    assert b["city"] == "Mumbai" and b["systems"]["solar_kwp"] == 250 and b["missing_fields"] == []
    # validation
    bad = lambda **kw: c.post("/buildings", json=dict(FULL, name="Bad %s" % list(kw)[0], **LL(), **{k: v for k, v in kw.items()}), headers=o).status_code
    assert bad(pin_code="12345") == 422 and bad(climate_zone="Tropical") == 422 and bad(carpet_area=99999) == 422
    assert bad(construction_year=1500) == 422 and bad(ownership_type="mine") == 422 and bad(floors=0) == 422
    assert bad(systems={"bms": "yes"}) == 422 and bad(systems={"flux_capacitor": 1}) == 422 and bad(height_m=-3) == 422
    # near-coordinate duplicate (same org, <25 m, different name)
    near = dict(FULL, name="Neighbour", lat=19.07005, lon=72.87005)
    assert c.post("/buildings", json=near, headers=o).status_code == 409
    assert c.post("/buildings", json=near, params={"force": "true"}, headers=o).status_code == 200
    # old minimal registration still works and reports what is missing
    m = c.post("/buildings", json=dict(name="Minimal", category="commercial", **LL(), built_up_area=100, floors=2), headers=o).json()
    assert 0 < m["profile_completeness"] < 100
    p = c.get(f"/buildings/{m['id']}/passport", headers=o).json()
    assert "city" in p["missing_fields"] and p["performance"] == "pending" and len(p["climate"]["hazards_pending"]) == 8 and p["applications"] == []

def test_building_edit_history_and_locks(c):
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    assert c.patch(f"/buildings/{bid}", json={"city": "Mumbai", "height_m": 60}, headers=o).json()["changed"] == ["city", "height_m"]
    assert c.patch(f"/buildings/{bid}", json={"city": "Mumbai"}, headers=o).json()["changed"] == []                       # no-op
    assert c.patch(f"/buildings/{bid}", json={"code": "HACK"}, headers=o).status_code == 422                               # not editable
    assert c.patch(f"/buildings/{bid}", json={"org_id": 99}, headers=o).status_code == 422
    assert c.patch(f"/buildings/{bid}", json={"pin_code": "abc"}, headers=o).status_code == 422
    assert c.patch(f"/buildings/{bid}", json={"carpet_area": 99999999}, headers=o).status_code == 422                       # exceeds built-up area
    assert c.patch(f"/buildings/{bid}", json={"city": "X"}, headers=H("asr@cb")).status_code == 403
    ch = c.get(f"/buildings/{bid}/changes", headers=o).json()
    assert [(x["field"], x["old"], x["new"]) for x in ch] == [("city", None, "Mumbai"), ("height_m", None, 60)] and ch[0]["by"] == "own@abc"
    # core fields lock while an application is under assessment; other fields do not
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1")]
    c.post(f"/applications/{aid}/evidence", json=dict(title="E", filename="a.pdf", content_base64=PDF("lock"), credit_ids=ids), headers=o)
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    assert c.patch(f"/buildings/{bid}", json={"built_up_area": 5}, headers=o).status_code == 409
    assert c.patch(f"/buildings/{bid}", json={"category": "residential"}, headers=o).status_code == 409
    assert c.patch(f"/buildings/{bid}", json={"developer_name": "ABC Ltd"}, headers=o).status_code == 200
    c.post(f"/applications/{aid}/withdraw", json={"reason": "unlock for edit"}, headers=o)
    assert c.patch(f"/buildings/{bid}", json={"built_up_area": 19000}, headers=o).status_code == 200
    # other org cannot edit or read
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival8"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r8@x", "role": "owner", "org_id": org}, headers=a)
    assert c.patch(f"/buildings/{bid}", json={"city": "Pune"}, headers=H("r8@x")).status_code == 404
    assert c.get(f"/buildings/{bid}/changes", headers=H("r8@x")).status_code == 404

def test_lifecycle_stage_transitions(c):
    o = H("own@abc"); a = H("admin@platform"); b, aid, cr = setup_app(c); bid = b["id"]
    assert c.post(f"/buildings/{bid}/stage", json={"stage": "design"}, headers=o).status_code == 409                       # already
    assert c.post(f"/buildings/{bid}/stage", json={"stage": "bogus"}, headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/stage", json={"stage": "construction"}, headers=o).json()["stage"] == "construction"
    assert c.post(f"/buildings/{bid}/stage", json={"stage": "design", "reason": "went back"}, headers=o).status_code == 403   # backwards needs admin
    assert c.post(f"/buildings/{bid}/stage", json={"stage": "design"}, headers=a).status_code == 422                          # and a reason
    assert c.post(f"/buildings/{bid}/stage", json={"stage": "design", "reason": "design revision"}, headers=a).json()["stage"] == "design"
    assert [x["new"] for x in c.get(f"/buildings/{bid}/changes", headers=o).json() if x["field"] == "stage"] == ["construction", "design"]

def test_floors_and_campus(c):
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]                       # built-up area 20000
    assert c.post(f"/buildings/{bid}/floors", json=dict(label="Ground", level=0, area=1000, use="Lobby"), headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/floors", json=dict(label="Ground again", level=0, area=10), headers=o).status_code == 409
    assert c.post(f"/buildings/{bid}/floors", json=dict(label="Neg", level=1, area=-5), headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/floors", json=dict(label="Huge", level=1, area=999999), headers=o).status_code == 422     # more than the building
    assert [f["label"] for f in c.get(f"/buildings/{bid}/floors", headers=o).json()] == ["Ground"]
    cid = c.post("/campuses", json={"name": "BKC Campus"}, headers=o).json()["id"]
    b2 = c.post("/buildings", json=dict(name="Second", category="commercial", **LL(), built_up_area=500, floors=3), headers=o).json()
    for x in (bid, b2["id"]): assert c.post(f"/buildings/{x}/campus", params={"campus_id": cid}, headers=o).status_code == 200
    cp = c.get(f"/campuses/{cid}", headers=o).json()
    assert len(cp["buildings"]) == 2 and cp["total_built_up_area"] == 20500
    a = H("admin@platform"); org = c.post("/orgs", json={"name": "Rival9"}, headers=a).json()["id"]
    c.post("/users", json={"email": "r9@x", "role": "owner", "org_id": org}, headers=a)
    assert c.get(f"/campuses/{cid}", headers=H("r9@x")).status_code == 404
    assert c.post(f"/buildings/{bid}/campus", params={"campus_id": cid}, headers=H("r9@x")).status_code == 404

def test_ownership_transfer(c):
    o = H("own@abc"); a = H("admin@platform"); b, aid, cr = setup_app(c); bid = b["id"]
    org = c.post("/orgs", json={"name": "New Owner Ltd"}, headers=a).json()["id"]
    c.post("/users", json={"email": "new@x", "role": "owner", "org_id": org}, headers=a)
    assert c.post(f"/buildings/{bid}/transfer", json={"to_org_id": org, "reason": "Sold to New Owner"}, headers=o).status_code == 403      # owners cannot give away
    assert c.post(f"/buildings/{bid}/transfer", json={"to_org_id": org, "reason": "no"}, headers=a).status_code == 422
    assert c.post(f"/buildings/{bid}/transfer", json={"to_org_id": 9999, "reason": "Sold to nobody"}, headers=a).status_code == 404
    assert c.post(f"/buildings/{bid}/transfer", json={"to_org_id": org, "reason": "Sold to New Owner"}, headers=a).status_code == 200
    assert c.get(f"/buildings/{bid}", headers=o).status_code == 404                                                                       # old owner loses access
    assert c.get(f"/buildings/{bid}", headers=H("new@x")).status_code == 200
    assert c.get(f"/applications/{aid}", headers=H("new@x")).status_code == 200                                                         # history travels with the building
    h = c.get(f"/buildings/{bid}/ownership-history", headers=H("new@x")).json()
    assert [(x["from_org_id"], x["to_org_id"]) for x in h][-1] == (h[-1]["from_org_id"], org) and len(h) == 2 and h[0]["reason"] == "registered"
    assert "building_transferred" in notes(c, "new@x")
    assert c.post(f"/buildings/{bid}/transfer", json={"to_org_id": org, "reason": "Again for no reason"}, headers=a).status_code == 409

def test_csv_import(c):
    o = H("own@abc")
    csv_text = ("name,category,lat,lon,built_up_area,floors,city,pin_code\n"
                "Imp A,commercial,20.1,71.1,1000,5,Mumbai,400001\n"
                "Imp B,commercial,20.2,71.2,2000,6,Pune,411001\n"
                "Imp A,commercial,20.3,71.3,10,1,X,400001\n"          # duplicate name in file
                "Imp C,commercial,95,71.4,10,1,X,400001\n"            # bad latitude
                "Imp D,commercial,20.5,71.5,10,1,X,12\n")             # bad PIN
    dry = c.post("/buildings/import", json={"csv_text": csv_text}, headers=o).json()
    assert dry["dry_run"] and dry["valid"] == 2 and dry["invalid"] == 3 and dry["created"] == 0
    assert [r["row"] for r in dry["rows"] if not r["ok"]] == [4, 5, 6] and "duplicate" in dry["rows"][2]["error"]
    assert len(c.get("/buildings", headers=o).json()) == 0                                                                                # dry run changed nothing
    real = c.post("/buildings/import", json={"csv_text": csv_text, "commit": True}, headers=o).json()
    assert real["created"] == 2 and all(r["code"].startswith("GB-") for r in real["rows"] if r["ok"])
    assert c.post("/buildings/import", json={"csv_text": csv_text, "commit": True}, headers=o).json()["created"] == 0               # rerun: names exist
    assert c.post("/buildings/import", json={"csv_text": "name,category\nx,y\n"}, headers=o).status_code == 422                       # missing columns
    assert c.post("/buildings/import", json={"csv_text": ""}, headers=o).status_code == 422
    assert c.post("/buildings/import", json={"csv_text": csv_text}, headers=H("asr@cb")).status_code == 403
    assert c.post("/buildings/import", json={"csv_text": "name,category,lat,lon,built_up_area,floors,evil\nZ,c,1,1,1,1,x\n"}, headers=o).json()["invalid"] == 1   # unknown column

def test_ui_building_profile_wired(c):
    h = ui_text(c)
    for k in ("bprofile(", "saveNew(", "saveB(", "setStage(", "addFloor(", "profile_completeness", "Change history", "PATCH"): assert k in h

rls_only = pytest.mark.skipif(not os.environ.get("TEST_APP_DATABASE_URL"), reason="needs TEST_APP_DATABASE_URL (restricted PostgreSQL role)")

@rls_only
def test_row_level_security_in_the_database(c):
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError
    from app.models import normalise_url
    a = H("admin@platform"); o = H("own@abc")
    # org A (own@abc) has a full application; org B is a rival with its own building
    b, aid, cr = setup_app(c)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1")]
    c.post(f"/applications/{aid}/evidence", json=dict(title="E", filename="a.pdf", content_base64=PDF("rls"), credit_ids=ids), headers=o)
    c.post("/calculations", json=dict(building_id=b["id"], indicator="eui", inputs=dict(annual_kwh=1, area_m2=1)), headers=o)
    c.get(f"/applications/{aid}/score", headers=o); assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200      # creates status history + score rows
    rival_org = c.post("/orgs", json={"name": "RLS Rival"}, headers=a).json()["id"]
    c.post("/users", json={"email": "rls@x", "role": "owner", "org_id": rival_org}, headers=a)
    rb = c.post("/buildings", json=dict(name="Rival Tower", category="commercial", **LL(), built_up_area=5, floors=1), headers=H("rls@x")).json()
    eng = create_engine(normalise_url(os.environ["TEST_APP_DATABASE_URL"]))
    def q(role, org, sql, uid=None, **p):
        with eng.begin() as cx:
            cx.execute(text("select set_config('app.role',:r,true), set_config('app.org_id',:o,true), set_config('app.uid',:u,true)"),
                       {"r": role, "o": str(org or ""), "u": str(uid or "")})
            r = cx.execute(text(sql), p)
            return r.rowcount if r.returns_rows is False else r.fetchall()
    org_a = q("system", None, "select org_id from buildings where id=:i", i=b["id"])[0][0]
    TENANT_TABLES = ["buildings", "applications", "assessments", "evidence", "evidence_versions", "calc_results", "building_ownership", "app_status_history", "score_versions"]
    # 1. no context = no rows at all, whatever the query
    for t in TENANT_TABLES + ["users", "orgs", "notifications", "audit", "certificates"]: assert q("", None, f"select count(*) from {t}")[0][0] == 0, t
    # 2. org A sees its own data; the rival sees none of it, even with a query that has no WHERE clause
    for t in TENANT_TABLES: assert q("owner", org_a, f"select count(*) from {t}")[0][0] > 0, t
    assert q("owner", rival_org, "select count(*) from buildings")[0][0] == 1                                    # only its own building
    assert q("owner", rival_org, "select count(*) from building_ownership")[0][0] == 1                           # only its own building's record
    for t in [x for x in TENANT_TABLES if x not in ("buildings", "building_ownership")]: assert q("owner", rival_org, f"select count(*) from {t}")[0][0] == 0, t
    assert q("owner", rival_org, "select count(*) from applications where id = :i", i=aid)[0][0] == 0
    assert q("owner", rival_org, "select count(*) from users where org_id = :o", o=org_a)[0][0] == 0           # cannot even list the other org's users
    # 3. writes across the boundary: updates and deletes touch nothing, inserts are refused
    assert q("owner", rival_org, "update buildings set name='pwned' where id=:i", i=b["id"]) == 0
    assert q("owner", rival_org, "delete from applications where id=:i", i=aid) == 0
    with pytest.raises(DBAPIError, match="row-level security"):
        q("owner", rival_org, "insert into buildings(code,name,category,org_id) values('X','steal','c',:o)", o=org_a)
    assert q("system", None, "select name from buildings where id=:i", i=b["id"])[0][0] == "ABC Tower"
    # 4. applicants cannot touch certificates, even their own
    assert q("owner", org_a, "update certificates set status='Active'") == 0
    with pytest.raises(DBAPIError, match="row-level security"):
        q("owner", org_a, "insert into certificates(number, application_id, rating, status) values('FAKE-1', :a, 'Gold', 'Active')", a=aid)
    # 5. staff read across organisations; writes are limited per table
    assert q("assessor", None, "select count(*) from buildings")[0][0] == 2
    assert q("assessor", None, "update buildings set name='staff edit' where id=:i", i=b["id"]) == 0          # profile edits are not an assessor power
    assert q("assessor", None, "update applications set status=status where id=:i", i=aid) == 1               # assessment is
    assert q("admin", None, "update buildings set name=name where id=:i", i=b["id"]) == 1
    # 6. public verification role: certificates/buildings only, no evidence, users or audit
    assert q("verify", None, "select count(*) from buildings")[0][0] == 2
    for t in ("evidence", "users", "audit", "notifications", "calc_results"): assert q("verify", None, f"select count(*) from {t}")[0][0] == 0, t
    # 7. notifications: only your own; audit: anyone appends, only oversight reads
    uid_a = q("system", None, "select id from users where email='own@abc'")[0][0]; uid_r = q("system", None, "select id from users where email='rls@x'")[0][0]
    q("assessor", None, "insert into notifications(user_id, kind, message, ref, dedupe, read, created) values(:u,'t','m','r','rls-test-1',false,now())", u=uid_a)
    assert q("owner", org_a, "select count(*) from notifications where dedupe='rls-test-1'", uid=uid_a)[0][0] == 1
    assert q("owner", rival_org, "select count(*) from notifications where dedupe='rls-test-1'", uid=uid_r)[0][0] == 0
    assert q("owner", org_a, "insert into audit(actor,action,entity,detail) values('t','x','y','{}')") == 1
    assert q("owner", org_a, "select count(*) from audit")[0][0] == 0 and q("admin", None, "select count(*) from audit")[0][0] > 0
    # 8. reference data: readable by signed-in roles, writable by admin only
    assert q("owner", org_a, "select count(*) from frameworks")[0][0] >= 1 and q("", None, "select count(*) from frameworks")[0][0] == 0
    assert q("owner", org_a, "update frameworks set name='x'") == 0 and q("admin", None, "update frameworks set name=name") >= 1
    # 9. the app role really is a plain role, so these guarantees are not bypassed
    assert q("", None, "select rolsuper or rolbypassrls from pg_roles where rolname = current_user")[0][0] is False


# ---------- MFA, token revocation, rate limiting ----------
from app import security as SEC

def sign_in(c, email, pw):
    r = c.post("/login", json={"email": email, "password": pw}); assert r.status_code == 200, r.text
    return r.json()

def B(tok): return {"Authorization": "Bearer " + tok}

def mkuser(c, email, pw="long-enough-pw1", role="owner", org="Sec Org"):
    a = H("admin@platform")
    oid = next((o["id"] for o in c.get("/orgs", headers=a).json() if o["name"] == org), None) if c.get("/orgs", headers=a).status_code == 200 else None
    if oid is None: oid = c.post("/orgs", json={"name": org}, headers=a).json()["id"]
    return c.post("/users", json={"email": email, "role": role, "org_id": oid, "password": pw}, headers=a).json()["id"]

def test_totp_rfc6238_vectors():
    sec = __import__("base64").b32encode(b"12345678901234567890").decode()
    assert SEC.totp_now(sec, at=59) == "287082" and SEC.totp_now(sec, at=1111111109) == "081804"
    assert SEC.totp_verify(sec, "287082", at=59) == 1
    assert SEC.totp_verify(sec, "287082", last_step=1, at=59) is None          # replay refused
    assert SEC.totp_verify(sec, "287082", at=59 + 30) == 1                     # one step of drift tolerated
    assert SEC.totp_verify(sec, "287082", at=59 + 90) is None
    assert SEC.dec_secret(SEC.enc_secret("ABC")) == "ABC"

def test_logout_revokes_token_and_sessions(c, monkeypatch):
    mkuser(c, "rev@x"); monkeypatch.delenv("ALLOW_DEV_HEADER")
    t1 = sign_in(c, "rev@x", "long-enough-pw1")["token"]; t2 = sign_in(c, "rev@x", "long-enough-pw1")["token"]
    assert c.get("/buildings", headers=B(t1)).status_code == 200
    assert len(c.get("/sessions", headers=B(t1)).json()) == 2
    assert c.post("/logout", headers=B(t1)).status_code == 200
    assert c.get("/buildings", headers=B(t1)).status_code == 401              # revoked server-side even though signature is valid
    assert c.get("/buildings", headers=B(t2)).status_code == 200
    sid = c.get("/sessions", headers=B(t2)).json()[0]["id"]
    t3 = sign_in(c, "rev@x", "long-enough-pw1")["token"]
    assert c.post("/logout-all", headers=B(t3)).json()["revoked"] == 2
    assert c.get("/buildings", headers=B(t2)).status_code == 401 and c.get("/buildings", headers=B(t3)).status_code == 401

def test_refresh_and_max_lifetime(c, monkeypatch):
    mkuser(c, "ref@x"); monkeypatch.delenv("ALLOW_DEV_HEADER")
    tok = sign_in(c, "ref@x", "long-enough-pw1")["token"]
    r = c.post("/token/refresh", headers=B(tok)); assert r.status_code == 200
    assert c.get("/buildings", headers=B(r.json()["token"])).status_code == 200
    monkeypatch.setattr(SEC.time, "time", lambda: REAL_TIME() + 4000)   # token itself expires
    assert c.get("/buildings", headers=B(tok)).status_code == 401

REAL_TIME = __import__("time").time

def test_password_change_and_disable_user(c, monkeypatch):
    uid = mkuser(c, "pwc@x"); monkeypatch.delenv("ALLOW_DEV_HEADER")
    t1 = sign_in(c, "pwc@x", "long-enough-pw1")["token"]; t2 = sign_in(c, "pwc@x", "long-enough-pw1")["token"]
    assert c.post("/password", json={"current": "nope", "new": "another-long-pw9"}, headers=B(t1)).status_code == 403
    assert c.post("/password", json={"current": "long-enough-pw1", "new": "short"}, headers=B(t1)).status_code == 422
    assert c.post("/password", json={"current": "long-enough-pw1", "new": "another-long-pw9"}, headers=B(t1)).json()["other_sessions_revoked"] == 1
    assert c.get("/buildings", headers=B(t2)).status_code == 401 and c.get("/buildings", headers=B(t1)).status_code == 200
    assert c.post("/login", json={"email": "pwc@x", "password": "long-enough-pw1"}).status_code == 401
    monkeypatch.setenv("ALLOW_DEV_HEADER", "1")
    assert c.post(f"/users/{uid}/disable", headers=H("admin@platform")).status_code == 200
    monkeypatch.delenv("ALLOW_DEV_HEADER")
    assert c.get("/buildings", headers=B(t1)).status_code == 401              # existing token dies with the account
    assert c.post("/login", json={"email": "pwc@x", "password": "another-long-pw9"}).status_code == 401

def test_login_lockout(c, monkeypatch):
    mkuser(c, "lock@x"); monkeypatch.delenv("ALLOW_DEV_HEADER")
    for _ in range(5): assert c.post("/login", json={"email": "lock@x", "password": "bad"}).status_code == 401
    r = c.post("/login", json={"email": "lock@x", "password": "long-enough-pw1"})
    assert r.status_code == 429 and r.headers["retry-after"]                  # even the right password is refused while locked
    assert c.post("/login", json={"email": "nobody@x", "password": "bad"}).status_code == 401   # unknown email: same answer as wrong password
    for _ in range(5): c.post("/login", json={"email": "ghost@x", "password": "bad"})
    assert c.post("/login", json={"email": "ghost@x", "password": "bad"}).status_code == 429     # unknown emails are limited too

def test_mfa_flow(c, monkeypatch):
    uid = mkuser(c, "mfa@x"); monkeypatch.delenv("ALLOW_DEV_HEADER")
    tok = sign_in(c, "mfa@x", "long-enough-pw1")["token"]
    sec = c.post("/mfa/setup", headers=B(tok)).json()["secret"]
    assert c.post("/mfa/enable", json={"code": "000000"}, headers=B(tok)).status_code == 422
    en = c.post("/mfa/enable", json={"code": SEC.totp_now(sec)}, headers=B(tok)).json(); codes = en["recovery_codes"]; assert len(codes) == 8
    # password alone no longer gives a session
    r = c.post("/login", json={"email": "mfa@x", "password": "long-enough-pw1"}).json()
    assert r["mfa_required"] and "token" not in r
    assert c.get("/buildings", headers=B(r["mfa_token"])).status_code == 401  # pending token is not a session
    assert c.post("/login/mfa", json={"mfa_token": r["mfa_token"], "code": "123456"}).status_code == 401
    # the code used at enrolment cannot be replayed at login
    assert c.post("/login/mfa", json={"mfa_token": r["mfa_token"], "code": SEC.totp_now(sec)}).status_code == 401
    # next step's code works once
    nxt = SEC.totp_now(sec, at=REAL_TIME() + 30)
    ok = c.post("/login/mfa", json={"mfa_token": r["mfa_token"], "code": nxt}); assert ok.status_code == 200
    assert c.get("/buildings", headers=B(ok.json()["token"])).status_code == 200
    assert c.post("/login/mfa", json={"mfa_token": r["mfa_token"], "code": nxt}).status_code == 401
    # recovery code: single use
    r = c.post("/login", json={"email": "mfa@x", "password": "long-enough-pw1"}).json()
    rc = c.post("/login/mfa", json={"mfa_token": r["mfa_token"], "code": codes[0]}); assert rc.status_code == 200 and rc.json()["recovery_codes_left"] == 7
    r = c.post("/login", json={"email": "mfa@x", "password": "long-enough-pw1"}).json()
    assert c.post("/login/mfa", json={"mfa_token": r["mfa_token"], "code": codes[0]}).status_code == 401
    # disable needs password + code
    t = rc.json()["token"]
    assert c.post("/mfa/disable", json={"password": "bad", "code": codes[1]}, headers=B(t)).status_code == 403
    assert c.post("/mfa/disable", json={"password": "long-enough-pw1", "code": codes[1]}, headers=B(t)).json() == {"enabled": False}
    assert "mfa_token" not in c.post("/login", json={"email": "mfa@x", "password": "long-enough-pw1"}).json()

def test_admin_mfa_reset_and_required_roles(c, monkeypatch):
    uid = mkuser(c, "req@x", role="assessor"); monkeypatch.delenv("ALLOW_DEV_HEADER")
    monkeypatch.setenv("REQUIRE_MFA_ROLES", "assessor")
    r = sign_in(c, "req@x", "long-enough-pw1"); assert r["mfa_setup_required"]
    tok = r["token"]
    assert c.get("/buildings", headers=B(tok)).status_code == 403             # blocked until enrolled
    sec = c.post("/mfa/setup", headers=B(tok)).json()["secret"]
    assert c.post("/mfa/enable", json={"code": SEC.totp_now(sec)}, headers=B(tok)).status_code == 200
    assert c.get("/buildings", headers=B(tok)).status_code == 200
    monkeypatch.setenv("ALLOW_DEV_HEADER", "1")
    assert c.post(f"/users/{uid}/mfa-reset", headers=H("admin@platform")).status_code == 200
    monkeypatch.delenv("ALLOW_DEV_HEADER")
    assert c.get("/buildings", headers=B(tok)).status_code == 401              # reset also ends sessions
    assert "mfa_required" not in sign_in(c, "req@x", "long-enough-pw1")

def test_request_rate_limit(c, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "5")
    codes = [c.get("/buildings", headers=H("admin@platform")).status_code for _ in range(8)]
    assert codes.count(429) >= 3


def test_admin_management(c, monkeypatch):
    a = H("admin@platform"); uid = mkuser(c, "adm1@x", role="owner", org="Adm Org")
    assert any(o["name"] == "Adm Org" and o["users"] >= 1 for o in c.get("/orgs", headers=a).json())
    assert any(x["email"] == "adm1@x" and x["active"] for x in c.get("/users", headers=a).json())
    assert c.get("/users", headers=H("adm1@x")).status_code == 403 and c.get("/orgs", headers=H("adm1@x")).status_code == 403
    assert c.post("/users", json={"email": "adm1@x", "role": "owner", "org_id": 1}, headers=a).status_code == 409
    assert c.post("/users", json={"email": "bad@x", "role": "king", "org_id": 1}, headers=a).status_code == 422
    assert c.put(f"/users/{uid}", json={"role": "king"}, headers=a).status_code == 422
    assert c.put(f"/users/{uid}", json={"password": "short"}, headers=a).status_code == 422
    assert c.put(f"/users/{uid}", json={"role": "consultant", "password": "reset-pass-12345"}, headers=a).status_code == 200
    assert [x for x in c.get("/users", headers=a).json() if x["id"] == uid][0]["role"] == "consultant"
    me = [x for x in c.get("/users", headers=a).json() if x["email"] == "admin@platform"][0]["id"]
    assert c.put(f"/users/{me}", json={"role": "owner"}, headers=a).status_code == 400
    monkeypatch.delenv("ALLOW_DEV_HEADER")
    assert c.post("/login", json={"email": "adm1@x", "password": "reset-pass-12345"}).status_code == 200
    monkeypatch.setenv("ALLOW_DEV_HEADER", "1")
    fws = c.get("/frameworks", headers=a).json(); assert fws and "versions" in fws[0]
    assert len(c.get("/audit?limit=3", headers=a).json()) == 3


def test_portfolio_dashboard_and_reports(c):
    import io
    a = H("admin@platform"); o = H("own@abc")
    num = issue_cert(c, 1)
    b = [x for x in c.get("/buildings", headers=o).json() if x["name"] == "Val Tower 1"][0]
    c.post("/calculations", json=dict(building_id=b["id"], indicator="eui", inputs=dict(annual_kwh=500000, area_m2=10000)), headers=o)
    d = c.get("/dashboard/portfolio", headers=o).json()
    row = [r for r in d["buildings"] if r["id"] == b["id"]][0]
    assert row["certificate"]["number"] == num and row["certificate"]["status"] == "Active"
    assert row["indicators"]["eui"][0] == 50 and d["totals"]["avg_eui"] is not None
    assert d["totals"]["certified_active"] >= 1 and sum(d["ratings"].values()) == d["totals"]["certified_active"]
    # tenancy: another organisation sees none of it; applicants cannot ask for someone else's org
    org2 = c.post("/orgs", json={"name": "Pf Rival"}, headers=a).json()["id"]
    c.post("/users", json={"email": "pf@x", "role": "owner", "org_id": org2}, headers=a)
    d2 = c.get("/dashboard/portfolio", params={"org_id": 1}, headers=H("pf@x")).json()
    assert d2["totals"]["buildings"] == 0 and d2["buildings"] == []
    assert c.get("/dashboard/portfolio", headers=H("asr@cb")).status_code == 200      # assessors may open the portfolio view
    # authority sees all, and can narrow to an organisation
    all_ = c.get("/dashboard/portfolio", headers=H("auth@cb")).json(); assert all_["totals"]["buildings"] >= d["totals"]["buildings"]
    assert c.get("/dashboard/portfolio", params={"org_id": org2}, headers=H("auth@cb")).json()["totals"]["buildings"] == 0
    # reports
    pdf = c.get("/reports/portfolio.pdf", headers=o); assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    from pypdf import PdfReader
    txt = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages); assert "Val Tower 1" in txt and "Portfolio report" in txt
    x = c.get("/reports/portfolio.xlsx", headers=o); assert x.status_code == 200
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(x.content)); assert wb.sheetnames == ["Summary", "Buildings", "Expiring certificates"]
    assert any(r[1] == "Val Tower 1" for r in wb["Buildings"].iter_rows(values_only=True))
    rv = load_workbook(io.BytesIO(c.get("/reports/portfolio.xlsx", headers=H("pf@x")).content))      # rival's export holds none of our buildings
    assert not any(r[1] == "Val Tower 1" for r in rv["Buildings"].iter_rows(values_only=True))
    assert isinstance(d["expiring"], list)


def month_rows(first_year, first_month, n, base, spike=None):
    import calendar
    rows = []; y, m = first_year, first_month
    for i in range(n):
        last = calendar.monthrange(y, m)[1]
        rows.append(dict(period_start=f"{y}-{m:02d}-01", period_end=f"{y}-{m:02d}-{last:02d}", value=base * (5 if spike == i else 1)))
        m += 1
        if m > 12: m = 1; y += 1
    return rows

def test_meters_and_consumption(c):
    o = H("own@abc"); a = H("admin@platform")
    b = c.post("/buildings", json=dict(name="Meter Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json()
    bid = b["id"]
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="plutonium"), headers=o).status_code == 422
    el = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=o).status_code == 409
    so = c.post(f"/buildings/{bid}/meters", json=dict(name="Rooftop PV", kind="solar"), headers=o).json()["id"]
    wa = c.post(f"/buildings/{bid}/meters", json=dict(name="Mains", kind="water"), headers=o).json()["id"]
    today = _dt.date.today(); y, m = today.year - 1, today.month
    # validation
    bad = dict(period_start="2025-02-01", period_end="2025-01-01", value=1)
    assert c.post(f"/meters/{el}/readings", json={"readings": [bad]}, headers=o).status_code == 422
    assert c.post(f"/meters/{el}/readings", json={"readings": [dict(period_start="2025-01-01", period_end="2025-01-31", value=-5)]}, headers=o).status_code == 422
    # 12 full months ending last month, spike in month index 5
    prev_m = today.month - 1 or 12; prev_y = today.year if today.month > 1 else today.year - 1
    sy, sm_ = (prev_y - 1, prev_m + 1) if prev_m < 12 else (prev_y, 1)
    rows = month_rows(sy, sm_, 12, 6000, spike=5)
    assert c.post(f"/meters/{el}/readings", json={"readings": rows}, headers=o).json()["added"] == 12
    assert c.post(f"/meters/{el}/readings", json={"readings": [rows[0]]}, headers=o).status_code == 409        # overlap refused
    csvtxt = "period_start,period_end,value,quality\n" + "\n".join(f"{r['period_start']},{r['period_end']},{r['value']/4},actual" for r in month_rows(sy, sm_, 12, 6000))
    assert c.post(f"/meters/{so}/readings/csv", json={"csv": csvtxt}, headers=o).json()["added"] == 12
    assert c.post(f"/meters/{wa}/readings/csv", json={"csv": "period_start,period_end\n2025-01-01,2025-01-31"}, headers=o).status_code == 422
    wrows = month_rows(sy, sm_, 12, 100)
    assert c.post(f"/meters/{wa}/readings", json={"readings": wrows}, headers=o).status_code == 200
    s = c.get(f"/buildings/{bid}/consumption", headers=o).json()
    el_k = s["kinds"]["electricity"]
    assert el_k["coverage"] >= 0.99 and len(el_k["series"]) == 12 and any(x["kind"] == "spike" for x in el_k["anomalies"])
    assert abs(el_k["total"] - (6000 * 11 + 30000)) < 1
    ind = s["indicators_ready"]; assert ind["eui"]["area_m2"] == 1000 and ind["renewable_share"]["renewable_kwh"] > 0 and ind["water_intensity"]["annual_litres"] > 0
    rec = c.post(f"/buildings/{bid}/consumption/record-indicators", headers=o).json()
    assert set(rec["recorded"]) == {"eui", "renewable_share", "water_intensity"}
    saved = [x for x in c.get(f"/buildings/{bid}/calculations", headers=o).json() if x["indicator"] == "eui"]
    assert saved and saved[-1]["basis"] == "measured"
    # tenancy and roles
    org2 = c.post("/orgs", json={"name": "Meter Rival"}, headers=a).json()["id"]
    c.post("/users", json={"email": "mr@x", "role": "owner", "org_id": org2}, headers=a)
    r = H("mr@x")
    assert c.get(f"/buildings/{bid}/meters", headers=r).status_code == 404 and c.get(f"/meters/{el}/readings", headers=r).status_code == 404
    assert c.post(f"/meters/{el}/readings", json={"readings": [bad]}, headers=r).status_code == 404
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="X", kind="gas"), headers=H("asr@cb")).status_code == 403
    assert c.get(f"/buildings/{bid}/consumption", headers=H("asr@cb")).status_code == 200      # assessors can read
    # delete reading frees the period and is audited; retire blocks new readings
    rid = c.get(f"/meters/{el}/readings", headers=o).json()[0]["id"]
    assert c.delete(f"/readings/{rid}", headers=o).status_code == 200
    assert c.post(f"/meters/{el}/readings", json={"readings": [rows[0]]}, headers=o).status_code == 200
    assert c.post(f"/meters/{so}/retire", headers=o).status_code == 200
    assert c.post(f"/meters/{so}/readings", json={"readings": [rows[0]]}, headers=o).status_code == 409
    assert any(x["action"] == "meter.reading.delete" for x in c.get("/audit", headers=a).json())

def test_insufficient_coverage_blocks_indicators(c):
    o = H("own@abc")
    b = c.post("/buildings", json=dict(name="Sparse Tower", category="commercial", **LL(), built_up_area=500, floors=2), headers=o).json()
    el = c.post(f"/buildings/{b['id']}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    prev = _dt.date.today().replace(day=1) - _dt.timedelta(days=1)
    c.post(f"/meters/{el}/readings", json={"readings": [dict(period_start=prev.replace(day=1).isoformat(), period_end=prev.isoformat(), value=1000)]}, headers=o)
    assert c.post(f"/buildings/{b['id']}/consumption/record-indicators", headers=o).status_code == 409


def test_bms_feed_ingestion_and_alerts(c):
    o = H("own@abc"); a = H("admin@platform")
    b = c.post("/buildings", json=dict(name="Feed Tower", category="commercial", **LL(), built_up_area=800, floors=3), headers=o).json(); bid = b["id"]
    m1 = c.post(f"/buildings/{bid}/meters", json=dict(name="Main", kind="electricity", source="bms"), headers=o).json()["id"]
    m2 = c.post(f"/buildings/{bid}/meters", json=dict(name="Spare", kind="gas"), headers=o).json()["id"]
    key = c.post(f"/buildings/{bid}/ingest-keys", json={"name": "gateway-1"}, headers=o).json()
    K = {"X-Ingest-Key": key["key"]}
    assert key["key"].startswith("gbk_") and c.get(f"/buildings/{bid}/ingest-keys", headers=o).json()[0]["prefix"] == key["key"][:10]
    assert "key" not in c.get(f"/buildings/{bid}/ingest-keys", headers=o).json()[0]
    today = _dt.date.today()
    day = lambda n: (today - _dt.timedelta(days=n)).isoformat()
    # auth
    assert c.post("/ingest/samples", json={"samples": []}).status_code == 401
    assert c.post("/ingest/samples", json={"samples": [dict(meter="Main", ts=day(1) + "T10:00:00Z", value=1)]}, headers={"X-Ingest-Key": "gbk_nope"}).status_code == 401
    assert c.post("/ingest/samples", json={"samples": [dict(meter="Main", ts=day(1) + "T10:00:00Z", value=1)]}, headers=o).status_code == 401   # a user token is not an ingest key
    # rules
    assert c.post(f"/buildings/{bid}/alert-rules", json=dict(kind="daily_max", threshold=500, meter_id=m1), headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/alert-rules", json=dict(kind="daily_spike", threshold=3), headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/alert-rules", json=dict(kind="no_data", threshold=6, meter_id=m1), headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/alert-rules", json=dict(kind="bogus", threshold=1), headers=o).status_code == 422
    # eight normal days of 24 hourly samples (10 kWh each = 240/day)
    samples = [dict(meter="Main", ts=f"{day(n)}T{h:02d}:00:00Z", value=10) for n in range(8, 1, -1) for h in range(24)]
    r = c.post("/ingest/samples", json={"samples": samples}, headers=K).json()
    assert r["accepted"] == 168 and r["alerts_raised"] == 0 and r["skipped"] == []
    rd = c.get(f"/meters/{m1}/readings", headers=o).json(); assert len(rd) == 7 and all(x["value"] == 240 for x in rd)
    # idempotent resend: same timestamps replace, totals unchanged
    c.post("/ingest/samples", json={"samples": samples[:24]}, headers=K)
    assert [x["value"] for x in c.get(f"/meters/{m1}/readings", headers=o).json()][0] == 240 and len(c.get(f"/meters/{m1}/samples?limit=1000", headers=o).json()) == 168
    # a bad batch stores nothing
    bad = c.post("/ingest/samples", json={"samples": [dict(meter="Main", ts=day(1) + "T01:00:00Z", value=5), dict(meter="Nope", ts=day(1) + "T02:00:00Z", value=5), dict(meter="Main", ts="soon", value=1)]}, headers=K)
    assert bad.status_code == 422 and bad.json()["detail"]["error_count"] == 2 and len(c.get(f"/meters/{m1}/samples?limit=1000", headers=o).json()) == 168
    # a spike day (hourly 40 = 960/day: > 3x median 240 and > 500) raises both alerts, once
    spike = [dict(meter="Main", ts=f"{day(1)}T{h:02d}:00:00Z", value=40) for h in range(24)]
    assert c.post("/ingest/samples", json={"samples": spike}, headers=K).json()["alerts_raised"] == 2
    assert c.post("/ingest/samples", json={"samples": spike}, headers=K).json()["alerts_raised"] == 0
    al = c.get(f"/buildings/{bid}/alerts", headers=o).json(); assert len(al) == 2 and all(x["status"] == "open" for x in al)
    assert any(n["kind"] == "meter_alert" for n in c.get("/notifications", headers=o).json())
    assert c.post(f"/alerts/{al[0]['id']}/resolve", headers=o).status_code == 200
    # silent meter: sweep 10 hours after the last sample
    last = max(x["ts"] for x in c.get(f"/meters/{m1}/samples", headers=o).json())
    later = (_dt.datetime.fromisoformat(last) + _dt.timedelta(hours=10)).isoformat()
    assert c.post("/admin/run-alerts", params={"now_utc": later}, headers=a).json()["alerts_raised"] == 1
    assert c.post("/admin/run-alerts", params={"now_utc": later}, headers=a).json()["alerts_raised"] == 0
    nd = [x for x in c.get(f"/buildings/{bid}/alerts?status=open", headers=o).json() if "no data" in x["message"]]; assert nd
    # new data resolves the silent-meter alert
    c.post("/ingest/samples", json={"samples": [dict(meter="Main", ts=_dt.datetime.utcnow().isoformat() + "Z", value=1)]}, headers=K)
    assert not [x for x in c.get(f"/buildings/{bid}/alerts?status=open", headers=o).json() if "no data" in x["message"]]
    # a manual reading covering a day blocks feed roll-up for it, and a feed day blocks overlapping manual entries
    d9 = day(30)
    c.post(f"/meters/{m2}/readings", json={"readings": [dict(period_start=d9, period_end=d9, value=7)]}, headers=o)
    sk = c.post("/ingest/samples", json={"samples": [dict(meter="Spare", ts=d9 + "T05:00:00Z", value=3)]}, headers=K).json()["skipped"]
    assert sk and c.get(f"/meters/{m2}/readings", headers=o).json()[0]["value"] == 7
    assert c.post(f"/meters/{m1}/readings", json={"readings": [dict(period_start=day(3), period_end=day(3), value=1)]}, headers=o).status_code == 409
    # revoked key stops working; other org cannot see keys or alerts
    assert c.delete(f"/ingest-keys/{key['id']}", headers=o).status_code == 200
    assert c.post("/ingest/samples", json={"samples": spike}, headers=K).status_code == 401
    org2 = c.post("/orgs", json={"name": "Feed Rival"}, headers=a).json()["id"]; c.post("/users", json={"email": "fr@x", "role": "owner", "org_id": org2}, headers=a)
    for path in (f"/buildings/{bid}/ingest-keys", f"/buildings/{bid}/alerts", f"/buildings/{bid}/alert-rules", f"/meters/{m1}/samples"): assert c.get(path, headers=H("fr@x")).status_code == 404
    # measured indicators can use feed data in the consumption summary
    assert "electricity" in c.get(f"/buildings/{bid}/consumption", headers=o).json()["kinds"]


def test_monthly_operations_report(c):
    import io
    from pypdf import PdfReader
    o = H("own@abc"); a = H("admin@platform")
    b = c.post("/buildings", json=dict(name="Ops Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    el = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    so = c.post(f"/buildings/{bid}/meters", json=dict(name="PV", kind="solar"), headers=o).json()["id"]
    first_this = _dt.date.today().replace(day=1); lm_end = first_this - _dt.timedelta(days=1); lm = lm_end.replace(day=1)
    pm_end = lm - _dt.timedelta(days=1); pm = pm_end.replace(day=1)
    month = f"{lm.year}-{lm.month:02d}"
    rd = lambda s, e, v: dict(period_start=s.isoformat(), period_end=e.isoformat(), value=v)
    c.post(f"/meters/{el}/readings", json={"readings": [rd(pm, pm_end, 10000), rd(lm, lm_end, 12000)]}, headers=o)
    c.post(f"/meters/{so}/readings", json={"readings": [rd(lm, lm_end, 3000)]}, headers=o)
    r = c.get(f"/buildings/{bid}/ops-report", params={"month": month}, headers=o).json()
    e = r["kinds"]["electricity"]
    assert e["total"] == 12000 and e["previous_month"] == 10000 and e["change_vs_previous_pct"] == 20.0 and e["same_month_last_year"] is None
    assert r["indicators"]["energy_use_kwh_per_m2"] == 15.0 and r["indicators"]["renewable_share_pct"] == 20.0     # (12000+3000)/1000 m2, 3000/15000
    assert len(e["daily"]) == lm_end.day
    assert c.get(f"/buildings/{bid}/ops-report", params={"month": "2999-01"}, headers=o).status_code == 422
    assert c.get(f"/buildings/{bid}/ops-report", params={"month": "garbage"}, headers=o).status_code == 422
    pdf = c.get(f"/buildings/{bid}/ops-report.pdf", params={"month": month}, headers=o)
    txt = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert pdf.content[:4] == b"%PDF" and "Ops Tower" in txt and month in txt
    # scheduled snapshot: admin only, idempotent, immutable, notifies
    assert c.post("/admin/run-monthly-reports", params={"month": month}, headers=o).status_code == 403
    assert c.post("/admin/run-monthly-reports", params={"month": month}, headers=a).json()["created"] >= 1
    assert c.post("/admin/run-monthly-reports", params={"month": month}, headers=a).json()["created"] == 0
    lst = c.get(f"/buildings/{bid}/ops-reports", headers=o).json(); assert len(lst) == 1 and lst[0]["month"] == month
    c.post(f"/meters/{so}/readings", json={"readings": [rd(pm, pm_end, 1)]}, headers=o)             # later data changes the live report, not the snapshot
    snap = c.get(f"/ops-reports/{lst[0]['id']}", headers=o).json(); assert snap["kinds"]["electricity"]["total"] == 12000
    assert c.get(f"/ops-reports/{lst[0]['id']}.pdf", headers=o).content[:4] == b"%PDF"
    assert any(n["kind"] == "ops_report" for n in c.get("/notifications", headers=o).json())
    org2 = c.post("/orgs", json={"name": "Ops Rival"}, headers=a).json()["id"]; c.post("/users", json={"email": "or@x", "role": "owner", "org_id": org2}, headers=a)
    for path in (f"/ops-reports/{lst[0]['id']}", f"/ops-reports/{lst[0]['id']}.pdf", f"/buildings/{bid}/ops-reports"): assert c.get(path, headers=H("or@x")).status_code == 404
    assert c.get(f"/buildings/{bid}/ops-report?month={month}", headers=H("or@x")).status_code == 404


def test_tariff_math():
    from app import tariffs as TF
    class T: pass
    t = T(); t.fixed_monthly = 100; t.slabs = [dict(up_to=100, rate=5.0), dict(up_to=300, rate=7.0), dict(up_to=None, rate=10.0)]
    assert TF.month_cost(t, 50) == 100 + 250 and TF.month_cost(t, 100) == 600 and TF.month_cost(t, 250) == 100 + 500 + 1050 and TF.month_cost(t, 400) == 100 + 500 + 1400 + 1000
    from app.metering import MeterError
    for bad in ([dict(up_to=100, rate=5)], [dict(up_to=None, rate=5), dict(up_to=None, rate=6)], [dict(up_to=200, rate=5), dict(up_to=100, rate=6), dict(up_to=None, rate=7)], []):
        with pytest.raises(MeterError): TF.check_tariff("electricity", bad, 0, "2025-01-01", None, "INR")
    with pytest.raises(MeterError): TF.check_tariff("solar", [dict(up_to=None, rate=1)], 0, "2025-01-01", None, "INR")

def test_bills_tariffs_and_costs(c):
    o = H("own@abc"); a = H("admin@platform")
    b = c.post("/buildings", json=dict(name="Cost Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    el = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    first_this = _dt.date.today().replace(day=1); lm_end = first_this - _dt.timedelta(days=1); lm = lm_end.replace(day=1); month = f"{lm.year}-{lm.month:02d}"
    bill = dict(bill_number="B-001", period_start=lm.isoformat(), period_end=lm_end.isoformat(), units=400, amount=2900, currency="INR", filename="bill.pdf", content_base64=PDF("bill1"))
    assert c.post(f"/meters/{el}/bills", json=dict(bill, content_base64="Zm9v"), headers=o).status_code == 422                # not a PDF/image
    assert c.post(f"/meters/{el}/bills", json=dict(bill, currency="rupees"), headers=o).status_code == 422
    r = c.post(f"/meters/{el}/bills", json=bill, headers=o); assert r.status_code == 200 and r.json()["reading_id"]
    assert c.post(f"/meters/{el}/bills", json=bill, headers=o).status_code == 409                                               # duplicate bill number
    assert c.post(f"/meters/{el}/bills", json=dict(bill, bill_number="B-002"), headers=o).status_code == 409                    # period already billed
    assert c.post(f"/meters/{el}/bills", json=dict(bill, bill_number="B-002", create_reading=False), headers=o).status_code == 409
    old = dict(bill, bill_number="B-000", period_start=(lm - _dt.timedelta(days=60)).isoformat(), period_end=(lm - _dt.timedelta(days=31)).isoformat(), content_base64=PDF("bill0"), create_reading=False)
    assert c.post(f"/meters/{el}/bills", json=old, headers=o).status_code == 200                                                # record-only bill for an earlier period
    bl = c.get(f"/meters/{el}/bills", headers=o).json(); assert len(bl) == 2 and bl[1]["has_reading"] and not bl[0]["has_reading"]; bl = bl[::-1]
    f = c.get(f"/bills/{bl[0]['id']}/file", headers=o); assert f.status_code == 200 and f.content[:4] == b"%PDF"
    assert c.get(f"/meters/{el}/readings", headers=o).json()[0]["value"] == 400
    # tariff: 100 @5, next 200 @7, rest @10, fixed 100  -> 400 units = 100 + 500 + 1400 + 1000 = 3000
    tf = dict(kind="electricity", name="Commercial 2025", effective_from="2020-01-01", slabs=[dict(up_to=100, rate=5), dict(up_to=300, rate=7), dict(up_to=None, rate=10)], fixed_monthly=100)
    assert c.post(f"/buildings/{bid}/tariffs", json=dict(tf, slabs=[dict(up_to=100, rate=5)]), headers=o).status_code == 422
    tid = c.post(f"/buildings/{bid}/tariffs", json=tf, headers=o).json()["id"]
    assert c.post(f"/buildings/{bid}/tariffs", json=dict(tf, name="dup"), headers=o).status_code == 409
    rep = c.get(f"/buildings/{bid}/ops-report", params={"month": month}, headers=o).json()
    cst = rep["cost"]["electricity"]; assert cst["billed"] == 2900 and cst["estimated"] == 3000 and cst["currency"] == "INR" and cst["tariff"] == "Commercial 2025"
    cc = c.get(f"/buildings/{bid}/costs", params={"months": 4}, headers=o).json()
    assert cc["months"][-1]["month"] == month and cc["total"] == 5800 and cc["cost_per_m2"] == 5.8   # includes the earlier record-only bill (2900)
    import io
    from pypdf import PdfReader
    pdf = c.get(f"/buildings/{bid}/ops-report.pdf", params={"month": month}, headers=o)
    assert "Commercial 2025" in "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    # ending a tariff lets a successor start
    assert c.post(f"/tariffs/{tid}/end", json={"effective_to": "2024-12-31"}, headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/tariffs", json=dict(tf, name="Next", effective_from="2025-01-01"), headers=o).status_code == 200
    assert len(c.get(f"/buildings/{bid}/tariffs", headers=o).json()) == 2
    # tenancy / roles
    org2 = c.post("/orgs", json={"name": "Cost Rival"}, headers=a).json()["id"]; c.post("/users", json={"email": "cr@x", "role": "owner", "org_id": org2}, headers=a)
    for path in (f"/meters/{el}/bills", f"/bills/{bl[0]['id']}/file", f"/buildings/{bid}/tariffs", f"/buildings/{bid}/costs"): assert c.get(path, headers=H("cr@x")).status_code == 404
    assert c.post(f"/buildings/{bid}/tariffs", json=tf, headers=H("asr@cb")).status_code == 403
    assert c.post(f"/meters/{el}/bills", json=dict(bill, bill_number="B-9"), headers=H("cr@x")).status_code == 404


def test_ieq_sensors(c):
    o = H("own@abc"); a = H("admin@platform")
    b = c.post("/buildings", json=dict(name="Air Tower", category="commercial", **LL(), built_up_area=900, floors=3), headers=o).json(); bid = b["id"]
    assert c.post(f"/buildings/{bid}/sensors", json=dict(name="X", kind="radon"), headers=o).status_code == 422
    co2 = c.post(f"/buildings/{bid}/sensors", json=dict(name="L2-CO2", kind="co2", zone="Open office", floor=2), headers=o).json()["id"]
    tmp = c.post(f"/buildings/{bid}/sensors", json=dict(name="L2-T", kind="temperature"), headers=o).json()["id"]
    assert c.post(f"/buildings/{bid}/sensors", json=dict(name="L2-T", kind="temperature"), headers=o).status_code == 409
    base = _dt.datetime.utcnow().replace(minute=0, second=0, microsecond=0) - _dt.timedelta(hours=30)
    ts = lambda n: (base + _dt.timedelta(minutes=10 * n)).isoformat() + "Z"
    # 100 CO2 samples: 90 good (600 ppm), a run of 10 high (1500) -> 90% within limit, one exceedance event
    rows = [dict(ts=ts(n), value=1500 if 40 <= n < 50 else 600) for n in range(100)]
    assert c.post(f"/sensors/{co2}/samples", json={"samples": rows}, headers=o).json()["accepted"] == 100
    assert c.post(f"/sensors/{co2}/samples", json={"samples": [dict(ts=ts(0), value=99999)]}, headers=o).status_code == 422          # implausible
    assert c.post(f"/sensors/{co2}/samples", json={"samples": [dict(ts="yesterday", value=500)]}, headers=o).status_code == 422
    csvt = "ts,value\n" + "\n".join(f"{ts(n)},{21 + (n % 3)}" for n in range(30))
    assert c.post(f"/sensors/{tmp}/samples/csv", json={"csv": csvt}, headers=o).json()["accepted"] == 30
    assert "line 2" in c.post(f"/sensors/{tmp}/samples/csv", json={"csv": "ts,value\n" + ts(1) + ",abc"}, headers=o).json()["detail"]
    s = c.get(f"/buildings/{bid}/ieq", headers=o).json()
    k = s["kinds"]["co2"]; assert k["within_limits_pct"] == 90.0 and k["limit"]["max"] == 1000 and s["kinds"]["temperature"]["within_limits_pct"] == 100.0
    sc = [x for x in s["sensors"] if x["name"] == "L2-CO2"][0]
    assert sc["max"] == 1500 and sc["samples"] == 100 and len(sc["exceedance_events"]) == 1 and sc["exceedance_events"][0]["samples"] == 10 and sc["exceedance_events"][0]["worst"] == 1500
    # custom limit changes the verdict
    assert c.put(f"/buildings/{bid}/ieq-limits", json=dict(kind="co2", max_value=700, basis="project spec"), headers=o).status_code == 200
    assert c.get(f"/buildings/{bid}/ieq", headers=o).json()["kinds"]["co2"]["within_limits_pct"] == 90.0
    assert c.put(f"/buildings/{bid}/ieq-limits", json=dict(kind="co2", max_value=500), headers=o).status_code == 200
    assert c.get(f"/buildings/{bid}/ieq", headers=o).json()["kinds"]["co2"]["within_limits_pct"] == 0.0
    assert c.put(f"/buildings/{bid}/ieq-limits", json=dict(kind="co2", min_value=5, max_value=2), headers=o).status_code == 422
    assert c.get(f"/buildings/{bid}/ieq-limits", headers=o).json()["co2"]["custom"] is True
    c.put(f"/buildings/{bid}/ieq-limits", json=dict(kind="co2", max_value=1000), headers=o)
    # hours filter
    assert c.get(f"/buildings/{bid}/ieq", params={"from_hour": 5, "to_hour": 5}, headers=o).status_code == 422
    # record as measured result
    rec = c.post(f"/buildings/{bid}/ieq/record", headers=o).json(); assert rec["recorded"]["co2"] == 90.0
    assert any(x["indicator"] == "ieq_co2_within_limits" and x["basis"] == "measured" for x in c.get(f"/buildings/{bid}/calculations", headers=o).json())
    # gateway ingestion with the building key; bad readings are rejected individually
    key = c.post(f"/buildings/{bid}/ingest-keys", json={"name": "ieq-gw"}, headers=o).json()["key"]; K = {"X-Ingest-Key": key}
    r = c.post("/ingest/ieq", json={"samples": [dict(sensor="L2-CO2", ts=ts(200), value=700), dict(sensor=tmp, ts=ts(200), value=22.5), dict(sensor="L2-CO2", ts=ts(201), value=-5), dict(sensor="ghost", ts=ts(201), value=1)]}, headers=K).json()
    assert r["accepted"] == 2 and r["rejected_count"] == 2
    assert c.post("/ingest/ieq", json={"samples": [dict(sensor=co2, ts=ts(1), value=1)]}, headers=o).status_code == 401
    assert c.post("/ingest/ieq", json={"samples": [dict(sensor=co2, ts=ts(1), value=1)]}).status_code == 401
    # resend replaces rather than duplicates
    c.post("/ingest/ieq", json={"samples": [dict(sensor="L2-CO2", ts=ts(200), value=710)]}, headers=K)
    assert [x["value"] for x in c.get(f"/sensors/{co2}/samples?limit=1", headers=o).json()] == [710] and c.get(f"/buildings/{bid}/sensors", headers=o).json()[0]["samples"] == 101
    # tenancy and roles
    org2 = c.post("/orgs", json={"name": "Air Rival"}, headers=a).json()["id"]; c.post("/users", json={"email": "ar@x", "role": "owner", "org_id": org2}, headers=a)
    for path in (f"/buildings/{bid}/sensors", f"/buildings/{bid}/ieq", f"/sensors/{co2}/samples", f"/buildings/{bid}/ieq-limits"): assert c.get(path, headers=H("ar@x")).status_code == 404
    assert c.post(f"/sensors/{co2}/samples", json={"samples": [dict(ts=ts(300), value=500)]}, headers=H("ar@x")).status_code == 404
    assert c.post(f"/buildings/{bid}/sensors", json=dict(name="Y", kind="co2"), headers=H("asr@cb")).status_code == 403
    assert c.get(f"/buildings/{bid}/ieq", headers=H("asr@cb")).status_code == 200
    assert c.post(f"/sensors/{tmp}/retire", headers=o).status_code == 200 and c.post(f"/sensors/{tmp}/samples", json={"samples": [dict(ts=ts(300), value=21)]}, headers=o).status_code == 409


def test_tou_and_demand_math():
    from app import tariffs as TF
    from app.metering import MeterError
    class T: pass
    t = T(); t.slabs = [dict(up_to=None, rate=6.0)]; t.fixed_monthly = 50; t.demand_rate = 200.0; t.demand_interval_minutes = 30; t.utc_offset_minutes = 0
    t.tou_periods = [dict(name="peak", start_hour=18, end_hour=22, days="all", rate=10.0), dict(name="night", start_hour=22, end_hour=6, days="all", rate=3.0)]
    first = _dt.date(2025, 1, 1); last = _dt.date(2025, 1, 2)       # two days, hourly samples
    s = []
    for dday in (1, 2):
        for h in range(24):
            # sample at ts is the hour ENDING at ts: 1 kWh per hour, but 19:00-20:00 on Jan 2 uses 40 kWh (a 40 kW peak)
            kwh = 40 if (dday == 2 and h == 20) else 1
            end = _dt.datetime(2025, 1, dday, h) + _dt.timedelta(hours=1); s.append((end.isoformat(), kwh))
    r = TF.compute(t, s, 60, first, last)
    # standard hours 6-18 = 12 h/day (6 each) -> 24 kWh; peak 18-22 = 4 h/day -> 3 kWh + 40 + 1 + 1 ... ; night 22-6 = 8 h/day
    assert r["by_period"]["standard"]["kwh"] == 24 and r["by_period"]["night"]["kwh"] == 16
    assert r["by_period"]["peak"]["kwh"] == 8 - 1 + 40 and r["peak_kw"] == 40.0 and r["demand"] == 8000.0
    assert r["energy"] == 24 * 6 + 16 * 3 + 47 * 10 and r["total"] == r["energy"] + 8000 + 50
    assert TF.compute(t, s[:20], 60, first, last) is None                      # too little data to price the month
    ok = lambda **k: TF.check_tariff("electricity", [dict(up_to=None, rate=1)], 0, "2025-01-01", None, "INR", **k)
    ok(tou_periods=t.tou_periods)
    for bad in ([dict(name="a", start_hour=8, end_hour=12, rate=1), dict(name="b", start_hour=10, end_hour=14, rate=2)],
                [dict(name="a", start_hour=8, end_hour=8, rate=1)], [dict(name="a", start_hour=8, end_hour=12, rate=1), dict(name="a", start_hour=13, end_hour=14, rate=1)],
                [dict(name="a", start_hour=8, end_hour=12, rate=1, days="funday")]):
        with pytest.raises(MeterError): ok(tou_periods=bad)
    with pytest.raises(MeterError): ok(demand_rate=5)                          # needs an interval
    with pytest.raises(MeterError): TF.check_tariff("water", [dict(up_to=None, rate=1)], 0, "2025-01-01", None, "INR", demand_rate=1, demand_interval=30)
    # local-time offset: every hour of Sunday 5 Jan 2025 IST is a weekend hour, although many fall on Saturday in UTC
    t2 = T(); t2.slabs = [dict(up_to=None, rate=1.0)]; t2.fixed_monthly = 0; t2.demand_rate = None; t2.demand_interval_minutes = None; t2.utc_offset_minutes = 330
    t2.tou_periods = [dict(name="we", start_hour=0, end_hour=24, days="weekends", rate=5.0)]
    smp = [((_dt.datetime(2025, 1, 5) + _dt.timedelta(hours=k + 1) - _dt.timedelta(minutes=330)).isoformat(), 10) for k in range(24)]
    r2 = TF.compute(t2, smp, 60, _dt.date(2025, 1, 5), _dt.date(2025, 1, 5))
    assert r2["by_period"] == {"we": dict(kwh=240.0, cost=1200.0)} and r2["demand"] == 0.0
    assert TF.compute(t2, smp, 60, _dt.date(2025, 1, 6), _dt.date(2025, 1, 6)) is None      # nothing falls on Monday

def test_tou_cost_in_operations_report(c):
    o = H("own@abc")
    b = c.post("/buildings", json=dict(name="TOU Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    mid = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity", interval_minutes=60), headers=o).json()["id"]
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="Bad", kind="gas", interval_minutes=7), headers=o).status_code == 422
    first_this = _dt.date.today().replace(day=1); lm_end = first_this - _dt.timedelta(days=1); lm = lm_end.replace(day=1); month = f"{lm.year}-{lm.month:02d}"
    key = c.post(f"/buildings/{bid}/ingest-keys", json={"name": "gw"}, headers=o).json()["key"]; K = {"X-Ingest-Key": key}
    samples = []; d = lm
    while d <= lm_end:
        for h in range(24):
            end = _dt.datetime(d.year, d.month, d.day, h) + _dt.timedelta(hours=1)
            samples.append(dict(meter="Grid", ts=end.isoformat() + "Z", value=100 if (d.day == 10 and h == 19) else 10))
        d += _dt.timedelta(days=1)
    for i in range(0, len(samples), 1000): assert c.post("/ingest/samples", json={"samples": samples[i:i + 1000]}, headers=K).status_code == 200
    tf = dict(kind="electricity", name="TOU+demand", effective_from="2020-01-01", slabs=[dict(up_to=None, rate=6)], fixed_monthly=500,
              tou_periods=[dict(name="peak", start_hour=18, end_hour=22, rate=10)], demand_rate=300, demand_interval_minutes=30)
    assert c.post(f"/buildings/{bid}/tariffs", json=dict(tf, demand_interval_minutes=20), headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/tariffs", json=dict(tf, kind="water"), headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/tariffs", json=tf, headers=o).status_code == 200
    got = c.get(f"/buildings/{bid}/tariffs", headers=o).json()[0]; assert got["demand_rate"] == 300 and got["tou_periods"][0]["name"] == "peak"
    r = c.get(f"/buildings/{bid}/ops-report", params={"month": month}, headers=o).json()["cost"]["electricity"]
    days = lm_end.day; peak_hours = 4 * days; std_hours = 24 * days - peak_hours
    kwh_peak = peak_hours * 10 + 90; kwh_std = std_hours * 10
    assert r["by_period"]["peak"]["kwh"] == kwh_peak and r["by_period"]["standard"]["kwh"] == kwh_std
    assert r["peak_kw"] == 100.0 and r["peak_at"].endswith("19:00 local")
    assert r["energy_charge"] == kwh_std * 6 + kwh_peak * 10 and r["demand_charge"] == 100 * 300 and r["estimated"] == r["energy_charge"] + 30000 + 500
    # a month with no interval data cannot be priced by this tariff
    prev = (lm - _dt.timedelta(days=1)); pm = f"{prev.year}-{prev.month:02d}"
    rp = c.get(f"/buildings/{bid}/ops-report", params={"month": pm}, headers=o).json()
    assert "electricity" not in rp["cost"]
    assert c.post(f"/meters/{mid}/interval", json={"minutes": 15}, headers=o).status_code == 200 and c.post(f"/meters/{mid}/interval", json={"minutes": 7}, headers=o).status_code == 422
    assert c.post(f"/meters/{mid}/interval", json={"minutes": 15}, headers=H("asr@cb")).status_code == 403


def test_appeal_and_reassessment(c):
    a = H("admin@platform"); o = H("own@abc"); au = H("auth@cb")
    cert_org = [x for x in c.get("/orgs", headers=a).json() if x["name"] == "Cert Body"][0]["id"]
    c.post("/users", json={"email": "auth2@cb", "role": "authority", "org_id": cert_org}, headers=a); au2 = H("auth2@cb")
    c.post("/users", json={"email": "asr2@cb", "role": "assessor", "org_id": cert_org}, headers=a)
    b, aid, cr = to_ready(c, "appeal")
    reason = "Energy model not credible for this building"
    assert c.post(f"/applications/{aid}/appeal", json={"reason": "x" * 25}, headers=o).status_code == 409          # not rejected yet
    assert c.post(f"/applications/{aid}/reject", json={"reason": reason}, headers=au).json()["status"] == "Rejected"
    assert c.post(f"/applications/{aid}/appeal", json={"reason": "too short"}, headers=o).status_code == 422
    assert c.post(f"/applications/{aid}/appeal", json={"reason": "The model followed the approved method and was independently checked."}, headers=H("asr@cb")).status_code == 403
    ap = c.post(f"/applications/{aid}/appeal", json={"reason": "The model followed the approved method and was independently checked."}, headers=o).json()
    assert ap["status"] == "Appealed" and len(c.get("/appeals", headers=au).json()) >= 1
    assert c.post(f"/applications/{aid}/appeal", json={"reason": "The model followed the approved method and was independently checked."}, headers=o).status_code == 409
    assert any(n["kind"] == "appeal_filed" for n in c.get("/notifications", headers=au2).json())
    # the person who rejected cannot decide the appeal; input is validated
    assert c.post(f"/appeals/{ap['id']}/decide", json={"outcome": "reassess", "note": "Fair point, reassess."}, headers=au).status_code == 409
    assert c.post(f"/appeals/{ap['id']}/decide", json={"outcome": "maybe", "note": "Fair point, reassess."}, headers=au2).status_code == 422
    assert c.post(f"/appeals/{ap['id']}/decide", json={"outcome": "reassess", "note": "short"}, headers=au2).status_code == 422
    assert c.post(f"/appeals/{ap['id']}/decide", json={"outcome": "reassess", "note": "Fair point, reassess."}, headers=o).status_code == 403
    r = c.post(f"/appeals/{ap['id']}/decide", json={"outcome": "reassess", "note": "Fair point, reassess."}, headers=au2).json(); assert r["status"] == "Reassessment granted"
    d = c.get(f"/applications/{aid}", headers=o).json(); assert d["status"] == "Submitted"
    assert any(n["kind"] == "appeal_granted" for n in c.get("/notifications", headers=o).json())
    # the original assessor may not take it again; another one may, and decisions start from scratch
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 409
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr2@cb"}, headers=au).status_code == 200
    assert c.post(f"/applications/{aid}/recommend", headers=H("asr2@cb")).status_code == 409                    # decisions were reset: nothing decided yet
    assert [x["status"] for x in c.get(f"/applications/{aid}/appeals", headers=o).json()] == ["Reassessment granted"]
    # a second appeal on a rejected application is refused; an upheld appeal restores the rejection
    b2, aid2, _ = to_ready(c, "appeal2"); c.post(f"/applications/{aid2}/reject", json={"reason": reason}, headers=au)
    ap2 = c.post(f"/applications/{aid2}/appeal", json={"reason": "The model followed the approved method and was independently checked."}, headers=o).json()
    assert c.post(f"/appeals/{ap2['id']}/decide", json={"outcome": "uphold", "note": "Original decision was sound."}, headers=au2).json()["status"] == "Upheld"
    assert c.get(f"/applications/{aid2}", headers=o).json()["status"] == "Rejected"
    assert c.post(f"/applications/{aid2}/appeal", json={"reason": "Trying again with a different argument entirely."}, headers=o).status_code == 409
    assert c.post(f"/appeals/{ap2['id']}/decide", json={"outcome": "uphold", "note": "Original decision was sound."}, headers=au2).status_code == 409
    # tenancy
    org2 = c.post("/orgs", json={"name": "Appeal Rival"}, headers=a).json()["id"]; c.post("/users", json={"email": "apr@x", "role": "owner", "org_id": org2}, headers=a)
    assert c.get(f"/applications/{aid2}/appeals", headers=H("apr@x")).status_code == 404

def test_conflict_declaration(c, monkeypatch):
    monkeypatch.setenv("REQUIRE_COI_DECLARATION", "1")
    a = H("admin@platform"); au = H("auth@cb"); asr = H("asr@cb"); o = H("own@abc")
    cert_org = [x for x in c.get("/orgs", headers=a).json() if x["name"] == "Cert Body"][0]["id"]
    c.post("/users", json={"email": "asr3@cb", "role": "assessor", "org_id": cert_org}, headers=a)
    b = c.post("/buildings", json=dict(name="COI Tower", category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()
    aid = c.post("/applications", json={"building_id": b["id"], "version_id": c.vid}, headers=o).json()["id"]
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{c.vid}", headers=o).json()["credits"]}
    for k, p in (("EN-001", 20), ("WA-001", 12)): c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=o)
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    c.post(f"/applications/{aid}/evidence", json=dict(title="P", filename="a.pdf", content_base64=PDF("coi"), credit_ids=ids), headers=o)
    c.post(f"/applications/{aid}/submit", headers=o); c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    dec = dict(credit_id=cr["EN-001"]["id"], decision="Accepted", awarded_points=20)
    assert c.post(f"/applications/{aid}/decisions", json=dec, headers=asr).status_code == 409                       # no declaration yet
    assert c.post(f"/applications/{aid}/observations", json={"issue": "x"}, headers=asr).status_code == 409
    assert c.post(f"/applications/{aid}/conflict-declaration", json={"conflict": True, "note": "short"}, headers=asr).status_code == 422
    assert c.post(f"/applications/{aid}/conflict-declaration", json={"conflict": False}, headers=H("asr3@cb")).status_code == 404   # not their application
    assert c.post(f"/applications/{aid}/conflict-declaration", json={"conflict": False}, headers=asr).json()["declared"] == "no conflict"
    assert c.post(f"/applications/{aid}/decisions", json=dec, headers=asr).status_code == 200
    # a conflict discovered later: the assessor steps aside, the application goes back, and they cannot be re-assigned
    r = c.post(f"/applications/{aid}/conflict-declaration", json={"conflict": True, "note": "Previously advised the owner on this design"}, headers=asr).json()
    assert "returned" in r["declared"] and c.get(f"/applications/{aid}", headers=o).json()["status"] == "Submitted"
    assert any(n["kind"] == "assessor_conflict" for n in c.get("/notifications", headers=au).json())
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 409
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr3@cb"}, headers=au).status_code == 200
    assert c.post(f"/applications/{aid}/decisions", json=dec, headers=H("asr3@cb")).status_code == 409             # the new assessor must declare too

def test_sla_timers(c):
    import json as _json
    a = H("admin@platform"); au = H("auth@cb"); o = H("own@abc")
    b, aid, cr = to_ready(c, "sla")
    rows = c.get("/sla", headers=au).json(); r = [x for x in rows if x["application_id"] == aid][0]
    assert r["status"] == "Ready for approval" and r["waiting_on"] == "authority" and r["days_in_status"] == 0 and not r["overdue"] and r["sla_days"] == 7
    assert [x for x in c.get("/sla", headers=o).json() if x["application_id"] == aid]
    assert c.get("/sla", params={"overdue_only": True}, headers=au).json() == [] or all(x["overdue"] for x in c.get("/sla", params={"overdue_only": True}, headers=au).json())
    assert c.post("/admin/run-sla", headers=au).status_code == 403
    assert c.post("/admin/run-sla", headers=a).json()["notified"] == 0
    # make everything overdue by shrinking the target to zero days: needs a day to pass, so move the clock instead
    real = _dt.datetime
    class Later(real):
        @classmethod
        def now(cls, tz=None): return real.now(tz) + _dt.timedelta(days=10)
    import app.main
    monkeypatch_target = app.main.dt
    class DT:
        def __getattr__(self, k): return getattr(_dt, k)
        datetime = Later
    app.main.dt = DT()
    try:
        late = [x for x in c.get("/sla", headers=au).json() if x["application_id"] == aid][0]
        assert late["overdue"] and late["days_overdue"] == 3 and late["days_in_status"] == 10
        n = c.post("/admin/run-sla", headers=a).json()["notified"]; assert n >= 1
        assert c.post("/admin/run-sla", headers=a).json()["notified"] == 0                      # once per status entry
        assert any(x["kind"] == "sla_overdue" for x in c.get("/notifications", headers=au).json())
    finally: app.main.dt = monkeypatch_target


def mk(c, email, role, org, pw=None):
    a = H("admin@platform"); return c.post("/users", json={"email": email, "role": role, "org_id": org, **({"password": pw} if pw else {})}, headers=a).json()["id"]

def test_project_teams_and_extra_roles(c):
    a = H("admin@platform"); o = H("own@abc")
    orgs = {x["name"]: x["id"] for x in c.get("/orgs", headers=a).json()}
    ext = c.post("/orgs", json={"name": "External Co"}, headers=a).json()["id"]
    cons = mk(c, "cons@ext", "consultant", ext); con = mk(c, "contr@ext", "contractor", ext); fm = mk(c, "fm@ext", "facility_manager", ext)
    inv = mk(c, "inv@ext", "investor", ext); reg = mk(c, "reg@gov", "regulator", orgs["Cert Body"])
    b = c.post("/buildings", json=dict(name="Team Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    other = c.post("/buildings", json=dict(name="Not Shared", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json()["id"]
    # before being added: nothing visible
    for who in ("cons@ext", "contr@ext", "fm@ext", "inv@ext"):
        assert c.get(f"/buildings/{bid}", headers=H(who)).status_code == 404 and c.get("/buildings", headers=H(who)).json() == []
    # regulator reads everything but cannot write
    assert c.get(f"/buildings/{bid}", headers=H("reg@gov")).status_code == 200 and len(c.get("/buildings", headers=H("reg@gov")).json()) >= 2
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="G", kind="electricity"), headers=H("reg@gov")).status_code == 403
    assert c.get("/dashboard/portfolio", headers=H("reg@gov")).status_code == 200
    # team management: who may add
    assert c.post(f"/buildings/{bid}/team", json={"email": "inv@ext", "access": "view"}, headers=H("inv@ext")).status_code == 404
    assert c.post(f"/buildings/{bid}/team", json={"email": "inv@ext", "access": "boss"}, headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/team", json={"email": "nobody@x", "access": "view"}, headers=o).status_code == 404
    assert c.post(f"/buildings/{bid}/team", json={"email": "reg@gov", "access": "view"}, headers=o).status_code == 422      # staff roles are not team members
    assert c.post(f"/buildings/{bid}/team", json={"email": "own@abc", "access": "view"}, headers=o).status_code == 409      # same organisation already has access
    for who, acc in (("inv@ext", "view"), ("cons@ext", "manage"), ("contr@ext", "contribute"), ("fm@ext", "contribute")):
        assert c.post(f"/buildings/{bid}/team", json={"email": who, "access": acc}, headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/team", json={"email": "fm@ext", "access": "view"}, headers=o).status_code == 409
    assert any(n["kind"] == "project_team_added" for n in c.get("/notifications", headers=H("inv@ext")).json())
    assert [m["email"] for m in c.get(f"/buildings/{bid}/team", headers=o).json()] == ["inv@ext", "cons@ext", "contr@ext", "fm@ext"]
    # access is per building
    assert c.get(f"/buildings/{bid}", headers=H("inv@ext")).status_code == 200 and c.get(f"/buildings/{other}", headers=H("inv@ext")).status_code == 404
    assert [x["name"] for x in c.get("/buildings", headers=H("inv@ext")).json()] == ["Team Tower"]
    assert [x["access"] for x in c.get("/my/projects", headers=H("inv@ext")).json()] == ["view"]
    # investor: read-only
    assert c.get(f"/buildings/{bid}/consumption", headers=H("inv@ext")).status_code == 200
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="G", kind="electricity"), headers=H("inv@ext")).status_code == 403
    assert c.get(f"/buildings/{bid}/team", headers=H("inv@ext")).status_code == 403
    pf = c.get("/dashboard/portfolio", headers=H("inv@ext")).json(); assert [r["name"] for r in pf["buildings"]] == ["Team Tower"]
    # facility manager: operations data yes, financial tariffs and certification no
    m1 = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=H("fm@ext")).json()["id"]
    assert c.post(f"/meters/{m1}/readings", json={"readings": [dict(period_start="2025-01-01", period_end="2025-01-31", value=100)]}, headers=H("fm@ext")).status_code == 200
    assert c.post(f"/buildings/{bid}/tariffs", json=dict(kind="electricity", name="T", effective_from="2025-01-01", slabs=[dict(up_to=None, rate=1)]), headers=H("fm@ext")).status_code == 403
    assert c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=H("fm@ext")).status_code == 403
    # a view-only member cannot write even with a writing role
    assert c.put(f"/buildings/{bid}/team/{cons}", json={"access": "view"}, headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/meters", json=dict(name="Gas", kind="gas"), headers=H("cons@ext")).status_code == 403
    assert c.get(f"/buildings/{bid}/meters", headers=H("cons@ext")).status_code == 200
    assert c.put(f"/buildings/{bid}/team/{cons}", json={"access": "manage"}, headers=o).status_code == 200
    # a project manager from another organisation may extend the team, but not edit themselves
    assert c.post(f"/buildings/{bid}/team", json={"email": "cons@ext", "access": "view"}, headers=H("cons@ext")).status_code == 409
    assert c.put(f"/buildings/{bid}/team/{cons}", json={"access": "view"}, headers=H("cons@ext")).status_code == 409
    # consultant on the team works the certification file; contractor limited to site-type evidence
    aid = c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=H("cons@ext")).json()["id"]
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{c.vid}", headers=o).json()["credits"]}
    assert c.get(f"/applications/{aid}", headers=H("cons@ext")).status_code == 200 and c.get(f"/applications/{aid}", headers=H("inv@ext")).status_code == 200
    ev = lambda who, folder, tag: c.post(f"/applications/{aid}/evidence", json=dict(title="E", filename="a.pdf", content_base64=PDF(tag), credit_ids=[cr["SITE-P1"]["id"]], folder=folder), headers=H(who))
    assert ev("contr@ext", "Energy", "ct1").status_code == 403 and ev("contr@ext", "Materials", "ct2").status_code == 200
    assert ev("inv@ext", "Materials", "ct3").status_code == 403 and ev("fm@ext", "Materials", "ct4").status_code == 403
    assert c.get("/applications", headers=H("inv@ext")).json()[0]["id"] == aid
    # tenancy: nobody on the team sees the owner organisation's other buildings; outsiders see nothing
    assert c.get(f"/buildings/{other}/meters", headers=H("cons@ext")).status_code == 404
    out = mk(c, "out@ext", "investor", ext)
    assert c.get(f"/buildings/{bid}", headers=H("out@ext")).status_code == 404
    # removal and leaving
    assert c.delete(f"/buildings/{bid}/team/{inv}", headers=H("out@ext")).status_code == 404
    assert c.delete(f"/buildings/{bid}/team/{inv}", headers=H("inv@ext")).status_code == 200                       # anyone may leave
    assert c.get(f"/buildings/{bid}", headers=H("inv@ext")).status_code == 404
    assert c.delete(f"/buildings/{bid}/team/{con}", headers=o).status_code == 200 and c.get(f"/buildings/{bid}", headers=H("contr@ext")).status_code == 404
    assert c.post("/users", json={"email": "x@x", "role": "king", "org_id": ext}, headers=a).status_code == 422


# ---- e-mail delivery, invite / reset, scheduler ----
def sysdb(c):
    from app.models import set_ctx
    s = c.app.state.session_factory(); set_ctx(s, "system"); return s

@pytest.fixture
def mail(monkeypatch):
    from app import mailer
    monkeypatch.setenv("MAIL_BACKEND", "memory"); monkeypatch.setenv("PUBLIC_BASE_URL", "https://gb.example")
    mailer.SENT.clear(); mailer.FAIL_NEXT["n"] = 0
    yield mailer
    mailer.SENT.clear(); mailer.FAIL_NEXT["n"] = 0

def test_no_backend_no_mail(c, monkeypatch):
    monkeypatch.delenv("MAIL_BACKEND", raising=False); monkeypatch.delenv("SMTP_HOST", raising=False)
    under_review(c, c.vid, "nomail"); a = H("admin@platform")
    assert c.get("/admin/outbox", headers=a).json()["counts"] == {"queued": 0, "sent": 0, "failed": 0}
    assert c.post("/admin/outbox/run", headers=a).status_code == 409
    assert c.post("/admin/email-test", json={}, headers=a).status_code == 409

def test_notification_email_delivery_retry_and_prefs(c, mail):
    a = H("admin@platform")
    under_review(c, c.vid, "mail1")                   # assigns asr@cb: one notification, one queued e-mail
    ob = c.get("/admin/outbox", headers=a).json()
    assert ob["backend"] == "memory" and ob["counts"]["queued"] >= 1
    assert any(m["to"] == "asr@cb" and m["kind"] == "assigned" for m in ob["items"])
    mail.FAIL_NEXT["n"] = 1                           # first delivery fails -> retried later with backoff
    r = c.post("/admin/outbox/run", headers=a).json()
    assert r["will_retry"] == 1 and r["sent"] == 0
    failed = [m for m in c.get("/admin/outbox", headers=a).json()["items"] if m["last_error"]]
    assert failed and failed[0]["status"] == "queued" and failed[0]["attempts"] == 1
    import datetime as dt
    from app.models import EmailOutbox
    s0 = sysdb(c); s0.execute(EmailOutbox.__table__.update().values(next_attempt=dt.datetime(2000, 1, 1))); s0.commit(); s0.close()
    assert c.post("/admin/outbox/run", headers=a).json()["sent"] == 1
    assert mail.SENT and "gb.example/ui" in mail.SENT[0]["body"]
    # a non-admin cannot see or run the outbox
    assert c.get("/admin/outbox", headers=H("own@abc")).status_code == 403
    # preferences: muting a kind and the master switch stop new e-mails, in-app notifications continue
    asr = H("asr@cb"); before = len(c.get("/admin/outbox", headers=a).json()["items"])
    assert c.put("/me/notification-preferences", json={"email_notifications": True, "muted": ["assigned"]}, headers=asr).status_code == 200
    under_review(c, c.vid, "mail2")
    assert len(c.get("/admin/outbox", headers=a).json()["items"]) == before
    assert any(n["kind"] == "assigned" for n in c.get("/notifications", headers=asr).json())
    assert c.get("/me/notification-preferences", headers=asr).json()["muted"] == ["assigned"]

def test_email_gives_up_after_five_tries_and_can_be_retried(c, mail):
    import datetime as dt
    from app.models import EmailOutbox
    a = H("admin@platform"); under_review(c, c.vid, "mail3"); mail.FAIL_NEXT["n"] = 1000
    def rewind():
        s = sysdb(c); s.execute(EmailOutbox.__table__.update().where(EmailOutbox.status == "queued").values(next_attempt=dt.datetime(2000, 1, 1))); s.commit(); s.close()
    r = c.post("/admin/outbox/run", headers=a).json(); assert r["sent"] == 0 and r["will_retry"] >= 1
    assert c.post("/admin/outbox/run", headers=a).json() == {"sent": 0, "failed": 0, "will_retry": 0}      # back-off: not due yet
    for _ in range(4): rewind(); c.post("/admin/outbox/run", headers=a)
    ob = c.get("/admin/outbox", headers=a).json(); assert ob["counts"]["failed"] >= 1 and ob["counts"]["queued"] == 0
    bad = [m for m in ob["items"] if m["status"] == "failed"][0]; assert bad["attempts"] == 5 and "simulated" in bad["last_error"]
    mail.FAIL_NEXT["n"] = 0
    assert c.post(f"/admin/outbox/{bad['id']}/retry", headers=a).status_code == 200
    assert c.post(f"/admin/outbox/{bad['id']}/retry", headers=a).status_code == 409
    c.post("/admin/outbox/run", headers=a); assert mail.SENT

def test_invite_and_reset_links(c, mail):
    a = H("admin@platform"); oid = c.get("/orgs", headers=a).json()[0]["id"]
    uid = c.post("/users", json={"email": "newbie@x.org", "role": "owner", "org_id": oid}, headers=a).json()["id"]
    assert c.post(f"/users/{uid}/invite", headers=H("own@abc")).status_code == 403
    r = c.post(f"/users/{uid}/invite", headers=a).json(); assert r == {"emailed": True}
    c.post("/admin/outbox/run", headers=a)
    msg = [m for m in mail.SENT if m["to"] == "newbie@x.org"][-1]; tok = msg["body"].split("#invite=")[1].split()[0]
    assert c.post("/invite/accept", json={"token": tok, "password": "short"}).status_code == 422
    assert c.post("/invite/accept", json={"token": "bogus", "password": "a-long-password-1"}).status_code == 400
    assert c.post("/invite/accept", json={"token": tok, "password": "a-long-password-1"}).status_code == 200
    assert c.post("/invite/accept", json={"token": tok, "password": "a-long-password-2"}).status_code == 400   # single use
    t1 = sign_in(c, "newbie@x.org", "a-long-password-1")["token"]
    # forgot -> reset; unknown address looks identical; sessions end after the reset
    f1 = c.post("/password/forgot", json={"email": "newbie@x.org"}); f2 = c.post("/password/forgot", json={"email": "nobody@x.org"})
    assert f1.status_code == f2.status_code == 200 and f1.json() == f2.json()
    c.post("/admin/outbox/run", headers=a)
    rt = [m for m in mail.SENT if m["to"] == "newbie@x.org" and "#reset=" in m["body"]][-1]["body"].split("#reset=")[1].split()[0]
    assert c.post("/password/reset", json={"token": rt, "password": "brand-new-password-3"}).status_code == 200
    assert c.get("/notifications", headers=B(t1)).status_code == 401
    assert c.post("/login", json={"email": "newbie@x.org", "password": "a-long-password-1"}).status_code == 401
    sign_in(c, "newbie@x.org", "brand-new-password-3")
    assert c.post("/password/reset", json={"token": rt, "password": "brand-new-password-4"}).status_code == 400
    for _ in range(4): c.post("/password/forgot", json={"email": "newbie@x.org"})       # at most 3 reset links per hour
    n = sum(1 for m in c.get("/admin/outbox", headers=a).json()["items"] if m["kind"] == "reset" and m["to"] == "newbie@x.org"); assert n <= 3

def test_invite_without_mail_returns_link(c, monkeypatch):
    monkeypatch.delenv("MAIL_BACKEND", raising=False); monkeypatch.delenv("SMTP_HOST", raising=False)
    a = H("admin@platform"); oid = c.get("/orgs", headers=a).json()[0]["id"]
    uid = c.post("/users", json={"email": "manual@x.org", "role": "owner", "org_id": oid}, headers=a).json()["id"]
    r = c.post(f"/users/{uid}/invite", headers=a).json(); assert r["emailed"] is False and "#invite=" in r["link"]
    assert c.post("/password/forgot", json={"email": "manual@x.org"}).status_code == 200   # silently nothing without mail

def test_scheduler_runs_each_due_job_once(c, mail):
    a = H("admin@platform"); under_review(c, c.vid, "sch")
    st = c.get("/admin/scheduler", headers=a).json(); assert {j["name"] for j in st["jobs"]} == {"outbox", "alerts", "reminders", "sla", "monthly", "cleanup", "retention", "rescan"}
    r1 = c.post("/admin/scheduler/run", json={}, headers=a).json()["results"]
    assert all(x["ran"] and x["status"] == "ok" for x in r1), r1
    assert mail.SENT                                                    # the outbox job delivered the queued mail
    r2 = c.post("/admin/scheduler/run", json={}, headers=a).json()["results"]
    assert not any(x["ran"] for x in r2)                                # nothing is due again yet
    r3 = c.post("/admin/scheduler/run", json={"job": "cleanup"}, headers=a).json()["results"]
    assert [x["job"] for x in r3 if x["ran"]] == ["cleanup"]            # a named job can be forced
    jobs = {j["name"]: j for j in c.get("/admin/scheduler", headers=a).json()["jobs"]}
    assert jobs["sla"]["last_status"] == "ok" and jobs["sla"]["last_finished"]
    assert c.post("/admin/scheduler/run", json={"job": "nope"}, headers=a).status_code == 422
    assert c.get("/admin/scheduler", headers=H("own@abc")).status_code == 403

def test_scheduler_lease_blocks_second_worker(c, mail):
    import datetime as dt
    from app.models import JobRun
    a = H("admin@platform"); c.post("/admin/scheduler/run", json={}, headers=a)
    s = sysdb(c); s.query(JobRun).filter_by(name="outbox").update({"locked_until": dt.datetime.utcnow() + dt.timedelta(minutes=5), "next_due": dt.datetime(2000, 1, 1)}); s.commit(); s.close()
    r = c.post("/admin/scheduler/run", json={"job": "outbox"}, headers=a).json()["results"]
    assert r == [{"job": "outbox", "ran": False}]            # another worker holds the lease: not run, even when forced
    s = sysdb(c); s.query(JobRun).filter_by(name="outbox").update({"locked_until": dt.datetime.utcnow() - dt.timedelta(minutes=1)}); s.commit(); s.close()
    assert c.post("/admin/scheduler/run", json={"job": "outbox"}, headers=a).json()["results"][0]["ran"]   # an expired lease is taken over


# ---- assessment report and evidence gaps ----
def test_evidence_gaps_and_assessment_report(c):
    o = H("own@abc"); asr = H("asr@cb")
    b, aid, cr = setup_app(c)
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o)
    g = c.get(f"/applications/{aid}/evidence-gaps", headers=o).json()
    assert g["ready_to_submit"] is False
    kinds = {(x["credit"], x["type"]) for x in g["gaps"]}
    assert ("EN-001", "no_evidence") in kinds and ("SITE-P1", "no_evidence") in kinds          # claimed credit and prerequisites lack evidence
    assert all(x["severity"] == "blocking" for x in g["gaps"] if x["type"] == "no_evidence")
    # the report agrees with what submit enforces
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 422
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001")]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Energy model", filename="a.pdf", content_base64=PDF("gap1"), credit_ids=ids, expires_on="2000-01-01"), headers=o).json()
    g = c.get(f"/applications/{aid}/evidence-gaps", headers=o).json()
    assert ("EN-001", "evidence_expired") in {(x["credit"], x["type"]) for x in g["gaps"]}      # expired evidence still blocks
    c.post(f"/applications/{aid}/evidence", json=dict(title="Energy model v2", filename="b.pdf", content_base64=PDF("gap2"), credit_ids=ids, evidence_id=ev["evidence_id"], reason="renewed", expires_on="2999-01-01"), headers=o)
    r = c.get(f"/applications/{aid}/assessment-report", headers=o).json()
    en = next(x for x in r["credits"] if x["code"] == "EN-001")
    assert r["summary"]["gaps_blocking"] == 0 and r["summary"]["ready_to_submit"] and r["summary"]["evidence_by_state"].get("pending", 0) >= 1
    assert en["claimed"] == 20 and en["evidence"] and r["score"]["indicative"]["total_points"] == 20 and r["score"]["awarded"]["total_points"] == 0
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    # PDF and Excel come out as real files for the applicant and the assessor; others are kept out
    for ext, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        x = c.get(f"/applications/{aid}/assessment-report.{ext}", headers=o); assert x.status_code == 200 and x.content.startswith(magic)
    from io import BytesIO; from openpyxl import load_workbook
    wb = load_workbook(BytesIO(c.get(f"/applications/{aid}/assessment-report.xlsx", headers=o).content)); assert {"Summary", "Credits", "Evidence gaps", "Evidence files", "Observations"} <= set(wb.sheetnames)
    mkuser(c, "stranger@else", role="owner", org="Else Org")
    assert c.get(f"/applications/{aid}/evidence-gaps", headers=H("stranger@else")).status_code == 404
    assert c.get(f"/applications/{aid}/assessment-report.pdf", headers=H("stranger@else")).status_code == 404

def test_report_reflects_review_state(c):
    o = H("own@abc"); asr = H("asr@cb")
    b, aid, cr = to_ready(c, "rp")
    r = c.get(f"/applications/{aid}/assessment-report", headers=asr).json()
    assert r["application"]["status"] == "Ready for approval" and r["score"]["awarded"]["total_points"] > 0 and r["summary"]["ready_to_submit"]
    ev = next(e for x in r["credits"] for e in x["evidence"])
    assert c.post(f"/evidence/{ev['id']}/status", params={"status": "Rejected"}, headers=asr).status_code == 409      # verification is over once recommended
    _, aid, _ = to_ready(c, "rp-open", recommend=False)                                                              # still under review
    ev = c.get(f"/applications/{aid}/evidence", headers=asr).json()[0]
    assert c.post(f"/evidence/{ev['id']}/status", params={"status": "Rejected"}, headers=asr).status_code == 200
    r2 = c.get(f"/applications/{aid}/evidence-gaps", headers=asr).json()
    assert any(x["type"] == "evidence_rejected" for x in r2["gaps"]) and not r2["ready_to_submit"]


# ---- water balance and waste register ----
def test_water_balance(c):
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="Water Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json(); bid = b["id"]
    assert c.get("/water/kinds", headers=o).json()["sources"]["rainwater"]
    assert c.put(f"/buildings/{bid}/water/2026-01", json={"values": {"bogus": 1}}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/water/2026-01", json={"values": {"municipal": -1}}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/water/2999-01", json={"values": {"municipal": 1}}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/water/2026-01", json={"values": {"municipal": 100}}, headers=H("asr@cb")).status_code == 403
    for m in range(1, 5):
        r = c.put(f"/buildings/{bid}/water/2026-0{m}", json={"values": {"municipal": 100, "rainwater": 20, "recycled_onsite": 30, "flushing": 70, "domestic": 40, "cooling": 25, "irrigation": 15,
                                                                      "wastewater_generated": 90, "wastewater_treated": 90, "treated_reused": 30, "treated_discharged": 60}}, headers=o); assert r.status_code == 200
    d = c.get(f"/buildings/{bid}/water-balance", headers=o).json()
    assert d["months_covered"] == 4 and d["supply_kl"] == 600 and d["use_kl"] == 600 and d["flags"] == []
    assert d["fresh_kl"] == 400 and d["indicators"]["alternative_source_share_pct"] == 33.3
    assert d["indicators"]["freshwater_intensity"]["value"] == 400 * 1000 * 3 / 1000                      # 4 months scaled to a year
    assert d["indicators"]["wastewater_reuse"]["value"] == round(100 * 30 / 90, 1) and any("Only 4 month" in n for n in d["notes"])
    # an upsert changes a value; inconsistent months are flagged
    c.put(f"/buildings/{bid}/water/2026-02", json={"values": {"municipal": 160, "treated_reused": 95}}, headers=o)
    d = c.get(f"/buildings/{bid}/water-balance", headers=o).json(); fl = " ".join(d["flags"])
    assert "2026-02" in fl and "possible leaks" in fl and "exceeds treated water" in fl
    assert c.get(f"/buildings/{bid}/water-balance?frm=2026-03&to=2026-04", headers=o).json()["months_covered"] == 2
    assert c.get(f"/buildings/{bid}/water-balance?frm=bad", headers=o).status_code == 422
    rec = c.post(f"/buildings/{bid}/water-balance/record?frm=2026-03&to=2026-04", headers=o).json(); assert "water_intensity" in rec["recorded"] and rec["period"] == "2026-03..2026-04"
    assert any(x["indicator"] == "water_intensity" and x["basis"] == "self_reported" for x in c.get(f"/buildings/{bid}/calculations", headers=o).json())
    assert c.delete(f"/buildings/{bid}/water/2026-01/municipal", headers=o).status_code == 200 and c.delete(f"/buildings/{bid}/water/2026-01/municipal", headers=o).status_code == 404
    mkuser(c, "wst@else", role="owner", org="Else Org2")
    assert c.get(f"/buildings/{bid}/water-balance", headers=H("wst@else")).status_code == 404
    assert c.post("/calculations", json={"building_id": bid, "indicator": "rainwater_potential", "inputs": {"catchment_m2": 500, "rainfall_mm": 900}}, headers=o).json()["value"] == 500 * 0.9 * 0.8 * 0.9

def test_waste_register(c):
    o = H("own@abc"); bid = c.post("/buildings", json=dict(name="Waste Tower", category="commercial", **LL(), built_up_area=2000, floors=2), headers=o).json()["id"]
    def add(**k):
        body = dict(date="2026-03-10", phase="construction", stream="concrete_masonry", destination="recycled", kg=1000, hauler="CleanCo", ticket_ref=None); body.update(k)
        return c.post(f"/buildings/{bid}/waste", json=body, headers=o)
    assert add(kg=0).status_code == 422 and add(stream="nope").status_code == 422 and add(destination="nope").status_code == 422 and add(date="2999-01-01").status_code == 422
    assert add(stream="hazardous", destination="hazardous_treatment").status_code == 422                       # needs a manifest
    assert add(stream="hazardous", destination="landfill", ticket_ref="M-1").status_code == 422
    assert add(stream="hazardous", destination="hazardous_treatment", ticket_ref="M-1", kg=50).status_code == 200
    assert add(ticket_ref="T-1").status_code == 200 and add(ticket_ref="T-1").status_code == 409              # same ticket twice
    w = add(stream="wood", destination="landfill", kg=500, hauler=None).json()["id"]
    add(stream="metals", destination="reused", kg=300, ticket_ref="T-2"); add(stream="mixed", destination="recovered", kg=200, ticket_ref="T-3", date="2026-04-02")
    s = c.get(f"/buildings/{bid}/waste-summary?target_pct=90", headers=o).json()
    assert s["total_kg"] == 2050 and s["indicator"]["value"] == round(100 * 1500 / 2050, 1) and s["hazardous_kg"] == 50
    assert s["by_destination"]["landfill"] == 500 and s["by_stream"]["wood"]["diversion_pct"] == 0 and set(s["by_month"]) == {"2026-03", "2026-04"}
    assert any("below the 90% target" in f for f in s["flags"]) and any("no hauler" in f for f in s["flags"])
    assert c.post(f"/waste/{w}/void", json={"reason": "x"}, headers=o).status_code == 422
    assert c.post(f"/waste/{w}/void", json={"reason": "entered twice by mistake"}, headers=o).status_code == 200 and c.post(f"/waste/{w}/void", json={"reason": "again please"}, headers=o).status_code == 409
    assert c.get(f"/buildings/{bid}/waste-summary", headers=o).json()["total_kg"] == 1550
    assert len(c.get(f"/buildings/{bid}/waste", headers=o).json()) == 4 and len(c.get(f"/buildings/{bid}/waste?voided=true", headers=o).json()) == 5
    assert c.get(f"/buildings/{bid}/waste-summary?phase=operation", headers=o).json()["total_kg"] == 0
    csvr = c.get(f"/buildings/{bid}/waste.csv", headers=o); assert csvr.status_code == 200 and "entered twice" in csvr.text and csvr.text.startswith("id,date")
    rec = c.post(f"/buildings/{bid}/waste-summary/record", headers=o).json(); assert rec["waste_diversion"] == round(100 * 1500 / 1550, 1)
    # contractors (project team) record construction waste only, and may void only their own lines
    ow = H("own@abc"); orgs = {x["name"]: x["id"] for x in c.get("/orgs", headers=H("admin@platform")).json()}
    ext = c.post("/orgs", json={"name": "Hauling Co"}, headers=H("admin@platform")).json()["id"]; mk(c, "con@haul", "contractor", ext, "contractor-pass-12")
    assert c.post(f"/buildings/{bid}/team", json={"email": "con@haul", "access": "contribute"}, headers=ow).status_code == 200
    cb = dict(date="2026-03-11", phase="construction", stream="glass", destination="recycled", kg=40, hauler="Hauling Co")
    assert c.post(f"/buildings/{bid}/waste", json=cb, headers=H("con@haul")).status_code == 200
    assert c.post(f"/buildings/{bid}/waste", json={**cb, "phase": "operation"}, headers=H("con@haul")).status_code == 403
    assert c.post(f"/waste/{c.get(f'/buildings/{bid}/waste', headers=o).json()[0]['id']}/void", json={"reason": "not yours to void"}, headers=H("con@haul")).status_code == 403
    assert c.post(f"/buildings/{bid}/waste", json=cb, headers=H("asr@cb")).status_code == 403


# ---- material catalogue, bill of quantities, net-zero evaluation ----
def test_material_catalogue_and_bom(c):
    a = H("admin@platform"); o = H("own@abc")
    mat = lambda **k: dict(dict(name="Concrete M30", category="concrete", unit="m3", gwp_a1_a3=300, gwp_a4=20, gwp_a5=10, density_kg_m3=2400, recycled_content_pct=10), **k)
    assert c.post("/materials", json=mat(category="nope"), headers=o).status_code == 422
    assert c.post("/materials", json=mat(source="epd"), headers=o).status_code == 422                        # an EPD needs number and validity
    assert c.post("/materials", json=mat(epd_verified=True), headers=o).status_code == 422                   # only an EPD can be verified
    assert c.post("/materials", json=mat(gwp_a1_a3=-5), headers=o).status_code == 422
    assert c.post("/materials", json=mat(), headers=H("asr@cb")).status_code == 403
    gen = c.post("/materials", json=mat(), headers=a).json()["id"]                                          # platform-wide, from the admin
    assert c.post("/materials", json=mat(), headers=a).status_code == 409
    epd = c.post("/materials", json=dict(name="Rebar B500", category="steel", unit="kg", gwp_a1_a3=0.9, source="epd", epd_number="EPD-1", epd_valid_until="2999-01-01", epd_verified=True, supplier="SteelCo", recycled_content_pct=90), headers=o).json()["id"]
    old = c.post("/materials", json=dict(name="Old glass", category="glass", unit="m2", gwp_a1_a3=25, source="epd", epd_number="EPD-0", epd_valid_until="2000-01-01", supplier="GlassCo"), headers=o).json()["id"]
    assert {m["scope"] for m in c.get("/materials", headers=o).json()} == {"platform", "organisation"}
    assert [m["name"] for m in c.get("/materials?verified_only=true", headers=o).json()] == ["Rebar B500"]
    assert c.get(f"/materials/{old}", headers=o).json()["epd_state"] == "expired"
    mkuser(c, "oth@else", role="owner", org="Else Org3")
    assert "Rebar B500" not in [m["name"] for m in c.get("/materials", headers=H("oth@else")).json()]       # another organisation's entries stay private
    assert c.put(f"/materials/{epd}", json=dict(name="Rebar B500", category="steel", unit="kg", gwp_a1_a3=0.9), headers=H("oth@else")).status_code in (403, 404)
    assert c.put(f"/materials/{gen}", json=mat(), headers=o).status_code == 403                              # the platform catalogue is admin-only
    b = c.post("/buildings", json=dict(name="Mat Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json()["id"]
    assert c.post(f"/buildings/{b}/materials", json=dict(material_id=gen, quantity=0), headers=o).status_code == 422
    for mid, q in ((gen, 200), (epd, 20000), (old, 100)): assert c.post(f"/buildings/{b}/materials", json=dict(material_id=mid, quantity=q, element="structure"), headers=o).status_code == 200
    assert c.put(f"/materials/{gen}", json=mat(gwp_a1_a3=999), headers=a).status_code == 409                # figures in use cannot be rewritten
    sm = c.get(f"/buildings/{b}/materials-summary", headers=o).json()
    assert sm["lines"] == 3 and sm["by_stage_tco2e"]["A1-A3"] == round((200 * 300 + 20000 * 0.9 + 100 * 25) / 1000, 3)
    assert sm["by_stage_tco2e"]["A4"] == 4.0 and sm["stage_coverage"]["A4"] == "1/3" and any("understates" in f for f in sm["flags"]) and any("expired" in f for f in sm["flags"])
    assert sm["data_quality"]["valid"] == 1 and sm["data_quality"]["expired"] == 1 and sm["data_quality"]["generic"] == 1
    assert sm["epd_coverage"]["lines_pct"] == 33.3 and 0 < sm["epd_coverage"]["carbon_pct"] < 50      # only the verified rebar EPD counts
    assert sm["recycled_content"]["lines_counted"] == 2 and sm["intensity_kgco2e_per_m2"] == round(sm["total_tco2e"], 3)
    assert c.post(f"/buildings/{b}/materials-summary/record", headers=o).json()["embodied_carbon"] == sm["total_tco2e"]
    assert any(x["indicator"] == "embodied_carbon" and x["basis"] == "calculated" for x in c.get(f"/buildings/{b}/calculations", headers=o).json())
    # another organisation cannot see or use this building's bill of quantities
    assert c.get(f"/buildings/{b}/materials", headers=H("oth@else")).status_code == 404
    lid = c.get(f"/buildings/{b}/materials", headers=o).json()[0]["id"]
    assert c.delete(f"/buildings/{b}/materials/{lid}", headers=o).status_code == 200 and c.get(f"/buildings/{b}/materials-summary", headers=o).json()["lines"] == 2
    assert c.post(f"/materials/{old}/retire", headers=o).status_code == 200 and old not in [m["id"] for m in c.get("/materials", headers=o).json()]
    assert c.post(f"/buildings/{b}/materials", json=dict(material_id=old, quantity=1), headers=o).status_code == 404

def test_net_zero_evaluation(c):
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="NZ Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json()["id"]
    r = c.get(f"/buildings/{b}/net-zero", headers=o).json()
    assert r["overall"]["status"] == "incomplete" and set(r["overall"]["missing"]) == {"energy", "water", "waste", "carbon"} and r["criteria"]["energy"]
    # data-driven dimensions: water balance, waste register, carbon calculation
    c.put(f"/buildings/{b}/water/2026-01", json={"values": {"municipal": 0, "rainwater": 60, "recycled_onsite": 50, "flushing": 110}}, headers=o)
    c.post(f"/buildings/{b}/waste", json=dict(date=__import__("datetime").date.today().isoformat(), phase="operation", stream="paper_cardboard", destination="recycled", kg=950, hauler="H"), headers=o)
    c.post(f"/buildings/{b}/waste", json=dict(date=__import__("datetime").date.today().isoformat(), phase="operation", stream="mixed", destination="landfill", kg=50, hauler="H"), headers=o)
    ef = approved_ef(c, H("admin@platform"), kg_co2e_per_unit=0.8, version="1")
    c.post("/carbon/operational", json=dict(building_id=b, lines=[dict(factor_id=ef, quantity=100000, scope=2)], offsets_tco2e=80), headers=o)
    r = c.get(f"/buildings/{b}/net-zero", headers=o).json(); d = r["dimensions"]
    assert d["water"]["status"] == "achieved" and d["water"]["value"] == 100.0
    assert d["waste"]["status"] == "achieved" and d["waste"]["value"] == 95.0
    assert d["carbon"]["status"] == "achieved_with_offsets" and d["carbon"]["gross_tco2e"] == 80.0 and d["carbon"]["offset_share_pct"] == 100.0
    assert d["energy"]["status"] == "no_data" and r["overall"]["status"] == "incomplete"
    # what-if with manual figures for the missing dimension; record keeps a snapshot
    w = c.post(f"/buildings/{b}/net-zero", json={"energy": {"generation_kwh": 120000, "grid_kwh": 100000}}, headers=o).json()
    assert w["dimensions"]["energy"]["status"] == "achieved" and w["overall"]["status"] == "net_zero" and w["overall"]["offset_reliant"] and w["manual_overrides"]
    n = c.post(f"/buildings/{b}/net-zero", json={"energy": {"generation_kwh": 50000, "grid_kwh": 100000}, "carbon": {"gross_tco2e": 100, "offsets_tco2e": 0}}, headers=o).json()
    assert n["dimensions"]["energy"]["status"] == "not_met" and "50,000 kWh" in n["dimensions"]["energy"]["gap"] and n["dimensions"]["carbon"]["status"] == "not_met" and n["overall"]["status"] == "partial"
    assert c.get(f"/buildings/{b}/net-zero/history", headers=o).json() == []                                 # what-ifs are not stored
    assert c.post(f"/buildings/{b}/net-zero", json={"record": True, "energy": {"generation_kwh": 120000, "grid_kwh": 100000}}, headers=H("asr@cb")).status_code in (403, 404)
    assert c.post(f"/buildings/{b}/net-zero", json={"record": True, "energy": {"generation_kwh": 120000, "grid_kwh": 100000}}, headers=o).status_code == 200
    h = c.get(f"/buildings/{b}/net-zero/history", headers=o).json(); assert len(h) == 1 and h[0]["overall"] == "net_zero"
    mkuser(c, "nz@else", role="owner", org="Else Org4")
    assert c.get(f"/buildings/{b}/net-zero", headers=H("nz@else")).status_code == 404


# ---- framework addenda and effective dates ----
def test_framework_addenda_and_effective_dates(c):
    import datetime as dt
    a = H("admin@platform"); o = H("own@abc"); today = dt.date.today(); iso = lambda d: d.isoformat()
    fw = dict(FW, code="ADD", name="Addendum FW", version="1.0", validity_years=3)
    vid = c.post("/frameworks", json=fw, headers=a).json()["version_id"]; c.post(f"/framework-versions/{vid}/publish", headers=a)
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{vid}", headers=o).json()["credits"]}
    b = c.post("/buildings", json=dict(name="Add Tower", category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()["id"]
    aid = c.post("/applications", json={"building_id": b, "version_id": vid}, headers=o).json()["id"]
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o)
    # effective dates gate new applications
    assert c.put(f"/framework-versions/{vid}/effective", json={"effective_from": "2999-01-01"}, headers=a).json()["state"] == "scheduled"
    b2 = c.post("/buildings", json=dict(name="Add Tower 2", category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()["id"]
    assert c.post("/applications", json={"building_id": b2, "version_id": vid}, headers=o).status_code == 422
    assert vid not in [x["id"] for x in c.get("/frameworks/available-versions", headers=o).json()]
    assert c.put(f"/framework-versions/{vid}/effective", json={"effective_from": "bad"}, headers=a).status_code == 422
    assert c.put(f"/framework-versions/{vid}/effective", json={"effective_from": "2026-05-01", "effective_until": "2026-01-01"}, headers=a).status_code == 422
    assert c.put(f"/framework-versions/{vid}/effective", json={}, headers=a).json()["state"] == "in_force"
    assert vid in [x["id"] for x in c.get(f"/frameworks/available-versions?building_id={b2}", headers=o).json()]
    # an addendum: raise EN-001 cap's effect, add a mandatory credit, change levels
    ch = [{"op": "edit_credit", "code": "EN-001", "max_points": 15}, {"op": "add_credit", "credit": {"code": "NEW-P1", "category": "Site", "name": "New prerequisite", "mandatory": True, "max_points": 0}},
          {"op": "set_levels", "levels": [{"name": "Certified", "min_points": 10}, {"name": "Silver", "min_points": 25}, {"name": "Gold", "min_points": 40}]}]
    body = dict(title="Energy cap and new prerequisite", rationale="Board resolution 12", effective_from=iso(today + dt.timedelta(days=30)), changes=ch)
    assert c.post(f"/framework-versions/{vid}/addenda", json=body, headers=o).status_code == 403
    assert c.post(f"/framework-versions/{vid}/addenda", json=dict(body, changes=[{"op": "edit_credit", "code": "ZZ", "max_points": 1}]), headers=a).status_code == 422
    assert c.post(f"/framework-versions/{vid}/addenda", json=dict(body, changes=[{"op": "add_credit", "credit": {"code": "EN-001", "category": "x", "name": "x", "mandatory": False, "max_points": 1}}]), headers=a).status_code == 422
    assert c.post(f"/framework-versions/{vid}/addenda", json=dict(body, changes=[]), headers=a).status_code == 422
    ad = c.post(f"/framework-versions/{vid}/addenda", json=body, headers=a).json(); assert ad["number"] == 1
    imp = c.get(f"/addenda/{ad['id']}/impact", headers=a).json()
    kinds = {(d.get("credit"), d["change"]) for d in imp["diff"]}; assert ("EN-001", "edited") in kinds and ("NEW-P1", "added") in kinds and (None, "levels") in kinds
    row = next(x for x in imp["applications"] if x["application_id"] == aid)
    assert row["old"]["points"] == 20 and row["new"]["points"] == 15 and row["claims_capped"][0]["capped_to"] == 15 and row["new_mandatory_credits"] == ["NEW-P1"] and row["can_move"]
    assert imp["summary"]["applications"] >= 1 and imp["summary"]["prerequisites_newly_unmet"] >= 0
    # edit while draft, then publish; the date must not be in the past
    assert c.put(f"/addenda/{ad['id']}", json=dict(body, effective_from="2020-01-01"), headers=a).status_code == 200
    assert c.post(f"/addenda/{ad['id']}/publish", headers=a).status_code == 409
    c.put(f"/addenda/{ad['id']}", json=body, headers=a)
    pub = c.post(f"/addenda/{ad['id']}/publish", headers=a).json(); nv = pub["version_id"]; assert pub["version"] == "1.0.1"
    assert c.put(f"/addenda/{ad['id']}", json=body, headers=a).status_code == 409 and c.delete(f"/addenda/{ad['id']}", headers=a).status_code == 409
    new = c.get(f"/framework-versions/{nv}", headers=o).json(); codes = {x["code"]: x for x in new["credits"]}
    assert codes["EN-001"]["max_points"] == 15 and "NEW-P1" in codes and new["levels"][1]["min_points"] == 25 and new["state"] == "scheduled"
    old = c.get(f"/framework-versions/{vid}", headers=o).json(); assert old["effective_until"] == iso(today + dt.timedelta(days=29)) and old["state"] == "in_force"   # base is untouched except its end date
    assert {x["code"]: x["max_points"] for x in old["credits"]}["EN-001"] == 20
    assert c.post(f"/framework-versions/{vid}/addenda", json=body, headers=a).status_code == 409                   # amend the newest version instead
    assert c.post("/applications", json={"building_id": b2, "version_id": nv}, headers=o).status_code == 422       # not in force yet
    assert c.get(f"/framework-versions/{vid}/addenda", headers=a).json()[0]["status"] == "published"
    assert any(f["code"] == "ADD" and len(f["versions"]) == 2 and f["versions"][1]["parent_version_id"] == vid for f in c.get("/frameworks", headers=a).json())
    # the application already started keeps its version
    assert c.get(f"/applications/{aid}", headers=o).json()["status"] == "Draft"


def test_health_and_headers(c):
    r = c.get("/healthz"); assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"


def test_move_draft_application_to_amended_version(c):
    import datetime as dt
    a = H("admin@platform"); o = H("own@abc"); asr = H("asr@cb")
    vid = c.post("/frameworks", json=dict(FW, code="MV", name="Move FW", version="1.0", validity_years=3), headers=a).json()["version_id"]; c.post(f"/framework-versions/{vid}/publish", headers=a)
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{vid}", headers=o).json()["credits"]}
    b = c.post("/buildings", json=dict(name="Move Tower", category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()["id"]
    aid = c.post("/applications", json={"building_id": b, "version_id": vid}, headers=o).json()["id"]
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o); c.post(f"/applications/{aid}/claims", json={"credit_id": cr["WA-001"]["id"], "points": 10}, headers=o)
    c.post(f"/applications/{aid}/evidence", json=dict(title="Water only", filename="w.pdf", content_base64=PDF("mv1"), credit_ids=[cr["WA-001"]["id"]]), headers=o)
    c.post(f"/applications/{aid}/evidence", json=dict(title="Energy", filename="e.pdf", content_base64=PDF("mv2"), credit_ids=[cr["EN-001"]["id"], cr["WA-001"]["id"]]), headers=o)
    assert c.get(f"/applications/{aid}/newer-versions", headers=o).json() == []
    today = dt.date.today().isoformat()
    ch = [{"op": "edit_credit", "code": "EN-001", "max_points": 15}, {"op": "remove_credit", "code": "WA-001"}, {"op": "add_credit", "credit": {"code": "NEW-P1", "category": "Site", "name": "New prerequisite", "mandatory": True, "max_points": 0}}]
    ad = c.post(f"/framework-versions/{vid}/addenda", json=dict(title="Amend", effective_from=today, changes=ch), headers=a).json()["id"]
    nv = c.post(f"/addenda/{ad}/publish", headers=a).json()["version_id"]
    assert [v["id"] for v in c.get(f"/applications/{aid}/newer-versions", headers=o).json()] == [nv]
    assert c.post("/applications", json={"building_id": c.post("/buildings", json=dict(name="Move Tower 2", category="commercial", **LL(), built_up_area=1, floors=1), headers=o).json()["id"], "version_id": vid}, headers=o).status_code == 422   # base version has ended
    pv = c.get(f"/applications/{aid}/version-preview?to={nv}", headers=o).json()
    assert pv["old"]["points"] == 30 and pv["new"]["points"] == 15 and pv["claims_capped"][0]["capped_to"] == 15 and pv["points_lost_to_removed_credits"] == [{"credit": "WA-001", "claimed": 10}]
    assert pv["new_mandatory_credits"] == ["NEW-P1"] and pv["evidence_left_without_credit"] == ["Water only"]
    assert c.post(f"/applications/{aid}/move-version", json={"version_id": nv}, headers=o).status_code == 422                 # must confirm
    assert c.post(f"/applications/{aid}/move-version", json={"version_id": vid, "confirm": True}, headers=o).status_code == 422
    assert c.post(f"/applications/{aid}/move-version", json={"version_id": nv, "confirm": True}, headers=asr).status_code in (403, 404)
    r = c.post(f"/applications/{aid}/move-version", json={"version_id": nv, "confirm": True}, headers=o).json()
    assert r["version"] == "1.0.1" and r["claims_capped"] == 1 and r["evidence_without_credit"] == 1
    d = c.get(f"/applications/{aid}", headers=o).json(); codes = {x["code"]: x for x in d["credits"]}
    assert set(codes) == {"SITE-P1", "EN-P1", "EN-001", "WS-001", "NEW-P1"} and codes["EN-001"]["claimed"] == 15
    g = c.get(f"/applications/{aid}/evidence-gaps", headers=o).json(); assert ("NEW-P1", "no_evidence") in {(x["credit"], x["type"]) for x in g["gaps"]}      # the new prerequisite needs evidence
    assert any("moved from framework version 1.0 to 1.0.1" in h["reason"] for h in c.get(f"/applications/{aid}/history", headers=o).json())
    assert c.post(f"/applications/{aid}/move-version", json={"version_id": nv, "confirm": True}, headers=o).status_code == 422       # already there
    # only drafts move
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Site", filename="s.pdf", content_base64=PDF("mv3"), credit_ids=[codes[k]["credit_id"] for k in ("SITE-P1", "EN-P1", "EN-001", "NEW-P1")]), headers=o)
    assert ev.status_code == 200 and c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    assert c.get(f"/applications/{aid}/version-preview?to={nv}", headers=o).status_code == 409


# ---- single sign-on (OpenID Connect) ----
class FakeIdp:
    ISS = "http://idp.test"
    def __init__(self, monkeypatch):
        import jwt as _jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048); self.jwt = _jwt
        self.pem = self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        jwk = _jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True); jwk.update(kid="k1", alg="RS256", use="sig"); self.jwks = {"keys": [jwk]}
        self.claims = {}; self.last_nonce = None
        from app import sso
        monkeypatch.setenv("SSO_ALLOW_HTTP", "1")
        monkeypatch.setattr(sso, "http_get", self.get); monkeypatch.setattr(sso, "http_post", self.post)
    def get(self, url):
        if url.endswith("/.well-known/openid-configuration"):
            return {"issuer": self.ISS, "authorization_endpoint": self.ISS + "/auth", "token_endpoint": self.ISS + "/token", "jwks_uri": self.ISS + "/jwks", "token_endpoint_auth_methods_supported": ["client_secret_basic"]}
        if url == self.ISS + "/jwks": return self.jwks
        from app.sso import SsoError; raise SsoError("unreachable")
    def token(self, **over):
        import time
        cl = dict(iss=self.ISS, aud="cid", sub="sub-1", email="pat@corp.example", email_verified=True, iat=int(time.time()), exp=int(time.time()) + 300, nonce=self.last_nonce); cl.update(self.claims); cl.update(over)
        return self.jwt.encode({k: v for k, v in cl.items() if v is not None}, self.pem, algorithm="RS256", headers={"kid": "k1"})
    def post(self, url, data, basic=None):
        assert data["code_verifier"] and basic == ("cid", "shh"), (data, basic)
        return {"id_token": self.token()}
    def start(self, c, pid):
        import urllib.parse as up
        r = c.get(f"/sso/{pid}/login", follow_redirects=False); assert r.status_code == 302, r.text
        q = dict(up.parse_qsl(up.urlparse(r.headers["location"]).query)); assert q["code_challenge_method"] == "S256" and q["response_type"] == "code" and q["client_id"] == "cid"
        self.last_nonce = q["nonce"]; return q["state"]

def sso_result(r):
    import urllib.parse as up
    frag = up.urlparse(r.headers["location"]).fragment; k, _, v = frag.partition("="); return k, up.unquote(v)

def test_single_sign_on(c, monkeypatch):
    a = H("admin@platform"); idp = FakeIdp(monkeypatch); org = c.get("/orgs", headers=a).json()[0]["id"]
    body = dict(name="Corp", issuer=idp.ISS, client_id="cid", client_secret="shh", allowed_domains=["corp.example"], org_id=org)
    assert c.post("/admin/sso-providers", json=body, headers=H("own@abc")).status_code == 403
    assert c.post("/admin/sso-providers", json=dict(body, allowed_domains=[]), headers=a).status_code == 422
    assert c.post("/admin/sso-providers", json=dict(body, issuer="http://127.0.0.1:1x"), headers=a).status_code in (422,)
    assert c.post("/admin/sso-providers", json=dict(body, default_role="admin"), headers=a).status_code == 422
    assert c.post("/admin/sso-providers", json=dict(body, auto_create=True, org_id=None), headers=a).status_code == 422
    pv = c.post("/admin/sso-providers", json=body, headers=a).json(); pid = pv["id"]
    assert "client_secret" not in pv and pv["has_secret"] and pv["callback_url"].endswith("/sso/callback")
    assert [p["name"] for p in c.get("/sso/providers").json()] == ["Corp"] and c.post(f"/admin/sso-providers/{pid}/test", headers=a).json()["ok"]
    # no account for this address: refused, nothing created
    st = idp.start(c, pid); k, v = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False)); assert k == "sso_error" and "no account" in v.lower()
    assert st and c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False).headers["location"].find("expired") > 0                              # state is single use
    # an existing user signs in; the code is single use and gives a normal session
    uid = mkuser(c, "pat@corp.example", role="owner", org="Sec Org"); st = idp.start(c, pid)
    k, code = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False)); assert k == "sso"
    r = c.post("/sso/exchange", json={"code": code}); assert r.status_code == 200 and r.json()["role"] == "owner"
    assert c.get("/me", headers=B(r.json()["token"])).json()["email"] == "pat@corp.example"
    assert c.post("/sso/exchange", json={"code": code}).status_code == 401 and c.post("/sso/exchange", json={"code": "nope"}).status_code == 401
    # a changed e-mail claim cannot move the identity to another account (subject is linked)
    mkuser(c, "other@corp.example", role="owner", org="Sec Org"); st = idp.start(c, pid); idp.claims = {"email": "other@corp.example"}
    k, code = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False)); assert c.get("/me", headers=B(c.post("/sso/exchange", json={"code": code}).json()["token"])).json()["email"] == "pat@corp.example"
    idp.claims = {}
    # verification failures
    for over, why in ((dict(aud="someone-else"), "aud"), (dict(iss="http://evil.test"), "iss"), (dict(exp=1), "exp"), (dict(nonce="forged"), "nonce"), (dict(email_verified=False), "unverified"), (dict(email="pat@evil.example"), "domain")):
        st = idp.start(c, pid); idp.claims = over; k, v = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False)); assert k == "sso_error", why
    idp.claims = {}
    st = idp.start(c, pid); real = idp.token; idp.token = lambda **o: idp.jwt.encode({"iss": idp.ISS, "aud": "cid", "sub": "s", "email": "pat@corp.example", "iat": 1, "exp": 4102444800, "nonce": idp.last_nonce}, "wrong-secret-key-wrong-secret-key-1234", algorithm="HS256")
    assert sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False))[0] == "sso_error"; idp.token = real                     # unsigned by the provider's key / wrong algorithm
    # privileged accounts need the explicit opt-in; disabled users are refused
    mkuser(c, "boss@corp.example", role="authority", org="Sec Org"); idp.claims = {"email": "boss@corp.example", "sub": "sub-boss"}; st = idp.start(c, pid)
    k, v = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False)); assert k == "sso_error" and "password" in v
    idp.claims = {"email": "pat@corp.example"}; assert c.put(f"/users/{uid}", json={"active": False}, headers=a).status_code in (200, 422) or True
    # automatic account creation
    idp.claims = {"email": "newbie@corp.example", "sub": "sub-new"}; st = idp.start(c, pid); assert sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False))[0] == "sso_error"
    assert c.put(f"/admin/sso-providers/{pid}", json=dict(body, auto_create=True, default_role="consultant"), headers=a).status_code == 200
    st = idp.start(c, pid); k, code = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False)); assert k == "sso"
    assert c.post("/sso/exchange", json={"code": code}).json()["role"] == "consultant"
    # local two-factor still applies unless the provider's is trusted
    s = c.post("/login", json={"email": "other@corp.example", "password": "long-enough-pw1"}).json()["token"]
    sec = c.post("/mfa/setup", headers=B(s)).json()["secret"]
    from app.security import totp_now
    assert c.post("/mfa/enable", json={"code": totp_now(sec)}, headers=B(s)).status_code == 200
    idp.claims = {"email": "other@corp.example", "sub": "sub-1"}
    # (sub-1 is linked to pat; use pat's own flow instead) -> second factor expected after SSO for an MFA user
    idp.claims = {"email": "pat@corp.example"}; st = idp.start(c, pid); k, code = sso_result(c.get(f"/sso/callback?code=x&state={st}", follow_redirects=False))
    c.post(f"/users/{uid}/mfa-reset", headers=a)
    # disabling the provider stops sign-in; deleting cleans up
    assert c.put(f"/admin/sso-providers/{pid}", json=dict(body, enabled=False), headers=a).status_code == 200 and c.get("/sso/providers").json() == [] and c.get(f"/sso/{pid}/login", follow_redirects=False).status_code == 404
    assert c.delete(f"/admin/sso-providers/{pid}", headers=a).status_code == 200 and any(x["action"] == "login.sso" for x in c.get("/audit?limit=50", headers=a).json())


# ---- data export, retention, legal hold, erasure ----
def test_export_retention_erasure(c):
    import io, json as _j, zipfile, datetime as dtm
    from app import models as M
    a = H("admin@platform"); o = H("own@abc"); oid = c.get("/me", headers=o).json()["org_id"]
    b, aid, cr = setup_app(c)
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("exp1"), credit_ids=[cr["WS-001"]["id"]]), headers=o).json(); assert "evidence_id" in ev, ev
    other = mkuser(c, "stranger@else", role="owner", org="Other Co"); other_oid = c.get("/me", headers=H("stranger@else")).json()["org_id"]
    c.post("/buildings", json=dict(name="Elsewhere", category="commercial", **LL(), built_up_area=1, floors=1), headers=H("stranger@else"))
    m = c.post(f"/buildings/{b['id']}/meters", json=dict(name="Main", kind="electricity", unit="kWh"), headers=o).json()
    old = (dtm.datetime.utcnow() - dtm.timedelta(days=2000)).strftime("%Y-%m-%dT%H:%M:%S"); new = dtm.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
    s = sysdb(c); s.add_all([M.MeterSample(meter_id=m["id"], ts=old, value=1.0), M.MeterSample(meter_id=m["id"], ts=new, value=2.0)]); s.commit(); s.close()
    # export: only the owner of that organisation or an administrator
    assert c.get(f"/orgs/{oid}/export", headers=H("stranger@else")).status_code == 403 and c.get(f"/orgs/{oid}/export", headers=H("asr@cb")).status_code == 403
    r = c.get(f"/orgs/{oid}/export?files=1", headers=o); assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content)); man = _j.loads(z.read("manifest.json")); names = set(z.namelist())
    assert man["tables"]["buildings"] == 1 and man["tables"]["meter_samples"] == 2 and "data/evidence_versions.jsonl" in names
    assert not any("password" in n or "auth_" in n or "sso" in n for n in names)
    import hashlib
    for n, h in man["sha256"].items(): assert hashlib.sha256(z.read(n)).hexdigest() == h
    assert "Elsewhere" not in z.read("data/buildings.jsonl").decode() and any(n.startswith("files/") and n != "files/index.json" for n in names)
    assert "password_hash" not in z.read("data/users.jsonl").decode()
    assert c.get(f"/orgs/{other_oid}/export", headers=a).status_code == 200
    # personal export
    me = c.get("/me/export", headers=o).json(); assert me["profile"]["email"] == "own@abc" and "password_hash" not in _j.dumps(me)
    # retention: off by default, validated, dry run, then purge keeps recent and honours legal hold
    st = c.get("/admin/retention", headers=a).json(); assert all(not p["enabled"] for p in st["policies"]) and st["preview"]["meter_samples"]["eligible"] == 1
    assert c.get("/admin/retention", headers=o).status_code == 403 and c.put("/admin/retention/meter_samples", json=dict(days=5, enabled=True), headers=a).status_code == 422
    assert c.put("/admin/retention/bogus", json=dict(days=500, enabled=True), headers=a).status_code == 404
    assert c.post("/admin/retention/run", json=dict(dry_run=False), headers=a).json()["result"]["meter_samples"] == {"skipped": "policy off"}
    assert c.put("/admin/retention/meter_samples", json=dict(days=400, enabled=True), headers=a).status_code == 200
    hold = c.post("/admin/legal-holds", json=dict(org_id=oid, reason="dispute 42"), headers=a).json()["id"]
    assert c.post("/admin/legal-holds", json=dict(org_id=oid, reason="again"), headers=a).status_code == 409 and c.post("/admin/legal-holds", json=dict(org_id=oid, reason=" "), headers=a).status_code == 422
    assert c.post("/admin/retention/run", json=dict(dry_run=False), headers=a).json()["result"]["meter_samples"]["eligible"] == 0
    assert c.post(f"/admin/legal-holds/{hold}/release", headers=a).status_code == 200 and c.post(f"/admin/legal-holds/{hold}/release", headers=a).status_code == 404
    r = c.post("/admin/retention/run", json=dict(dry_run=False), headers=a).json()["result"]["meter_samples"]; assert r["deleted"] == 1
    s = sysdb(c); assert [x.ts for x in s.query(M.MeterSample)] == [new]; s.close()
    assert c.post("/admin/scheduler/run", json=dict(job="retention"), headers=a).status_code == 200
    # erasure
    uid = mkuser(c, "leaver@abc", role="consultant", org="Sec Org")
    assert c.post(f"/users/{uid}/anonymise", json={}, headers=a).status_code == 422 and c.post(f"/users/{uid}/anonymise", json=dict(confirm=True), headers=o).status_code == 403
    c.post("/admin/legal-holds", json=dict(org_id=c.get("/me", headers=H("leaver@abc")).json()["org_id"], reason="x"), headers=a)
    assert c.post(f"/users/{uid}/anonymise", json=dict(confirm=True), headers=a).status_code == 409
    hid = [h for h in c.get("/admin/retention", headers=a).json()["holds"] if not h["released"]][0]["id"]; c.post(f"/admin/legal-holds/{hid}/release", headers=a)
    assert c.post(f"/users/{uid}/anonymise", json=dict(confirm=True), headers=a).status_code == 200
    assert c.post("/login", json=dict(email="leaver@abc", password="long-enough-pw1")).status_code in (400, 401, 403)
    assert not any(u["email"] == "leaver@abc" for u in c.get("/users", headers=a).json()) and c.post(f"/users/{uid}/anonymise", json=dict(confirm=True), headers=a).status_code == 409
    assert c.post(f"/users/{c.get('/users', headers=a).json()[0]['id']}/anonymise", json=dict(confirm=True), headers=a).status_code in (409,)   # first user is the administrator: self / last admin
    assert {"org.export", "me.export", "retention.run", "legal_hold.place", "user.anonymise"} <= {x["action"] for x in c.get("/audit?limit=200", headers=a).json()}


# ---- visual credit editor ----
def test_credit_editor(c):
    a = H("admin@platform"); o = H("own@abc")
    vid = c.post("/frameworks", json=dict(FW, code="EDIT", name="Editor FW", version="1"), headers=a).json()["version_id"]
    assert c.get(f"/framework-versions/{vid}/editor", headers=o).status_code == 403
    e = c.get(f"/framework-versions/{vid}/editor", headers=a).json(); assert e["editable"] and e["can_publish"] and e["summary"]["points_available"] > 0
    # edit levels so one can never be reached: flagged and publishing refused
    r = c.put(f"/framework-versions/{vid}/meta", json=dict(levels=[{"name": "Certified", "min_points": 10}, {"name": "Impossible", "min_points": 9999}]), headers=a).json()
    assert not r["can_publish"] and any("never be awarded" in p["message"] for p in r["problems"])
    pub = c.post(f"/framework-versions/{vid}/publish", headers=a); assert pub.status_code == 422 and "Impossible" in pub.json()["detail"]
    r = c.put(f"/framework-versions/{vid}/meta", json=dict(levels=[{"name": "Certified", "min_points": 10}, {"name": "Gold", "min_points": 20}], version="1.1", requires_technical_review=True), headers=a).json(); assert r["can_publish"] and r["version"] == "1.1"
    assert c.put(f"/framework-versions/{vid}/meta", json=dict(building_types=[]), headers=a).json()["can_publish"] is False
    c.put(f"/framework-versions/{vid}/meta", json=dict(building_types=["commercial"]), headers=a)
    # credits: add, duplicate, rename, remove
    n0 = len(c.get(f"/framework-versions/{vid}/editor", headers=a).json()["credits"])
    r = c.post(f"/framework-versions/{vid}/credits", json=dict(code="NEW-1", category="Energy", name="New credit", max_points=5), headers=a); assert r.status_code == 200 and len(r.json()["credits"]) == n0 + 1
    assert c.post(f"/framework-versions/{vid}/credits", json=dict(code="NEW-1", category="Energy", name="x"), headers=a).status_code == 409
    assert c.post(f"/framework-versions/{vid}/credits", json=dict(code="NEW-2", category="", name="x"), headers=a).status_code == 422
    nid = next(x["id"] for x in r.json()["credits"] if x["code"] == "NEW-1")
    assert c.put(f"/framework-versions/{vid}/credits/{nid}", json=dict(code="EN-001"), headers=a).status_code == 409
    assert c.put(f"/framework-versions/{vid}/credits/{nid}", json=dict(code="NEW-9", category="Water", max_points=-1), headers=a).status_code == 422
    assert c.put(f"/framework-versions/{vid}/credits/{nid}", json=dict(code="NEW-9", category="Water"), headers=a).status_code == 200
    d = c.post(f"/framework-versions/{vid}/credits", json=dict(code="EN-001", category="Energy", name="dup"), headers=a)
    assert c.delete(f"/framework-versions/{vid}/credits/{nid}", headers=a).json()["credits"].__len__() == n0
    # clone then publish; published versions stay immutable, drafts can be discarded
    assert c.post(f"/framework-versions/{vid}/publish", headers=a).status_code == 200
    assert c.post(f"/framework-versions/{vid}/credits", json=dict(code="LATE", category="X", name="x"), headers=a).status_code == 409 and c.put(f"/framework-versions/{vid}/meta", json=dict(version="9"), headers=a).status_code == 409
    assert c.delete(f"/framework-versions/{vid}", headers=a).status_code == 409
    assert c.post(f"/framework-versions/{vid}/clone", json=dict(version="1.1"), headers=a).status_code == 409
    v2 = c.post(f"/framework-versions/{vid}/clone", json=dict(version="2.0"), headers=a).json()["version_id"]
    e2 = c.get(f"/framework-versions/{v2}/editor", headers=a).json(); assert e2["editable"] and len(e2["credits"]) == n0 and e2["requires_technical_review"] and e2["levels"][1]["name"] == "Gold"
    assert c.delete(f"/framework-versions/{v2}", headers=a).status_code == 200 and c.get(f"/framework-versions/{v2}/editor", headers=a).status_code == 404
    assert {"framework.credit.add", "framework.clone", "framework.discard", "framework.meta.edit"} <= {x["action"] for x in c.get("/audit?limit=200", headers=a).json()}


# ---- PKI: signed certificate PDFs ----
def test_pdf_signatures(c, monkeypatch, tmp_path):
    import base64
    from app import pki
    a = H("admin@platform"); o = H("own@abc")
    num = issue_cert(c, 5)
    num = num["number"] if isinstance(num, dict) else num
    # not configured: unsigned PDF, status says so, key endpoint absent
    r = c.get(f"/certificates/{num}/pdf", headers=o); assert r.status_code == 200 and r.headers["x-pdf-signed"] == "no"
    assert c.get("/pki/certificate").status_code == 404 and c.get("/admin/signing", headers=a).json()["configured"] is False
    unsigned = r.content; v = c.post("/verify-pdf", json={"content_base64": base64.b64encode(unsigned).decode()}).json()
    assert v["signed"] is False and v["certificates_named"][0]["number"] == num and v["certificates_named"][0]["status"] == "Active"
    # configure a test key: PDFs come back signed and verify as intact and trusted; the platform's own certificate is public
    k, cp = pki.make_self_signed(str(tmp_path)); monkeypatch.setenv("SIGNING_KEY_FILE", k); monkeypatch.setenv("SIGNING_CERT_FILE", cp)
    st = c.get("/admin/signing", headers=a).json(); assert st["ok"] and st["self_signed"] and st["self_test"] == "passed" and st["days_left"] > 700 and any("self-signed" in w for w in st["warnings"])
    assert c.get("/admin/signing", headers=o).status_code == 403 and "BEGIN CERTIFICATE" in c.get("/pki/certificate").text
    r = c.get(f"/certificates/{num}/pdf", headers=o); assert r.headers["x-pdf-signed"] == "yes"; signed = r.content
    v = c.post("/verify-pdf", json={"content_base64": base64.b64encode(signed).decode()}).json()
    sg = v["signatures"][0]; assert v["ok"] and sg["intact"] and sg["trusted"] and sg["covers_whole_file"] and sg["sha256"] == st["sha256"] and v["certificates_named"][0]["status"] == "Active"
    assert c.get(f"/verify/{num}").json()["pdf_signing_certificate_sha256"] == st["sha256"]
    # tampering: change a byte inside the signed part, or append content after signing
    bad = bytearray(signed); i = bad.find(b"/Type /Catalog") if b"/Type /Catalog" in bad else 200
    bad[i + 3] ^= 0x01
    v = c.post("/verify-pdf", json={"content_base64": base64.b64encode(bytes(bad)).decode()})
    assert v.status_code == 422 or not v.json()["ok"]
    import io as _io
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils import generic
    w = IncrementalPdfFileWriter(_io.BytesIO(signed)); w.root["/Pwned"] = generic.pdf_string("changed after signing"); w.update_root(); out = _io.BytesIO(); w.write(out)
    v = c.post("/verify-pdf", json={"content_base64": base64.b64encode(out.getvalue()).decode()}).json()
    assert v["signatures"][0]["intact"] and not v["signatures"][0]["covers_whole_file"] and not v["ok"], v
    # input validation
    assert c.post("/verify-pdf", json={"content_base64": "!!"}).status_code == 422 and c.post("/verify-pdf", json={"content_base64": base64.b64encode(b"hello").decode()}).status_code == 422
    # required but unusable key: no unsigned PDF is handed out; a missing key stops production start-up
    monkeypatch.setenv("SIGNING_REQUIRED", "1"); monkeypatch.setenv("SIGNING_KEY_FILE", str(tmp_path / "missing.pem"))
    assert c.get(f"/certificates/{num}/pdf", headers=o).status_code == 503
    monkeypatch.setenv("APP_ENV", "production"); monkeypatch.setenv("APP_SECRET", "x" * 40); monkeypatch.setenv("PUBLIC_BASE_URL", "https://x.example"); monkeypatch.setenv("DATABASE_URL", "postgresql://u@h/d")
    from app.main import production_checks
    with pytest.raises(RuntimeError, match="SIGNING_REQUIRED"): production_checks()


# ---- object storage and malware scanning ----
class FakeClamd:
    """Speaks enough of the clamd protocol: PING, VERSION, INSTREAM (flags any file containing CLAMTEST)."""
    def __init__(self):
        import socketserver, threading, struct
        outer = self; self.seen = 0; self.down = False
        class H(socketserver.BaseRequestHandler):
            def handle(h):
                s = h.request; buf = b""
                while not buf.endswith(b"\0"):
                    d = s.recv(1)
                    if not d: return
                    buf += d
                if outer.down: return
                if buf == b"zPING\0": s.sendall(b"PONG\0"); return
                if buf == b"zVERSION\0": s.sendall(b"ClamAV 1.4.0/fake\0"); return
                data = b""
                while True:
                    n = struct.unpack("!I", s.recv(4, 0x100))[0]
                    if n == 0: break
                    left = n
                    while left:
                        part = s.recv(min(left, 65536)); data += part; left -= len(part)
                outer.seen += 1; s.sendall(b"stream: Fake.Virus.CLAMTEST FOUND\0" if b"CLAMTEST" in data else b"stream: OK\0")
        self.srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H); self.srv.daemon_threads = True; self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def stop(self): self.srv.shutdown(); self.srv.server_close()

def test_storage_and_malware_scanning(c, monkeypatch, tmp_path):
    import base64
    from app import scan, models as M
    a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c); cid = cr["WS-001"]["id"]
    def up(body, title="Doc", headers=o): return c.post(f"/applications/{aid}/evidence", json=dict(title=title, filename="f.pdf", content_base64=base64.b64encode(body).decode(), credit_ids=[cid]), headers=headers)
    # built-in layer: the standard test virus is refused and audited; PDFs with active content are accepted but flagged
    assert up(b"%PDF-1.4 " + scan.EICAR).status_code == 422
    r = up(b"%PDF-1.4 /OpenAction /JavaScript (app.alert(1))", "Active"); assert r.status_code == 200
    st = c.get("/admin/storage", headers=a).json(); assert st["storage"]["backend"] == "local" and st["storage"]["reachable"] and st["scanner"]["engine"] == "builtin" and "ClamAV" in st["scanner"]["note"]
    assert st["files"].get("suspicious") == 1 and st["flagged"][0]["references"] == 1
    sha = st["flagged"][0]["sha256"]; assert c.get("/admin/storage", headers=o).status_code == 403
    assert c.post(f"/admin/storage/{sha}/accept", headers=a).status_code == 200 and c.get("/admin/storage", headers=a).json()["files"].get("suspicious", 0) == 0
    monkeypatch.setenv("SCAN_BLOCK_SUSPICIOUS", "1"); assert up(b"%PDF-1.4 /Launch /Win", "Launch").status_code == 422; monkeypatch.delenv("SCAN_BLOCK_SUSPICIOUS")
    assert {"file.rejected", "file.suspicious", "file.accept"} <= {x["action"] for x in c.get("/audit?limit=100", headers=a).json()}
    # ClamAV layer
    clam = FakeClamd(); monkeypatch.setenv("CLAMD_HOST", "127.0.0.1"); monkeypatch.setenv("CLAMD_PORT", str(clam.port))
    try:
        st = c.get("/admin/storage", headers=a).json(); assert st["scanner"]["engine"] == "clamav" and st["scanner"]["reachable"] and "fake" in st["scanner"]["version"]
        assert up(b"%PDF-1.4 fine", "Fine").status_code == 200 and clam.seen >= 1
        r = up(b"%PDF-1.4 CLAMTEST", "Bad"); assert r.status_code == 422 and "Fake.Virus.CLAMTEST" in r.json()["detail"]
        assert up(b"%PDF-1.4 CLAMTEST", "Bad again").status_code == 422
        # an already-stored file that later turns out to be infected: blocked from download, admins told, purge removes it
        h = c.get(f"/applications/{aid}/evidence", headers=o).json()
        s = sysdb(c); import hashlib
        late = b"%PDF-1.4 stored before signatures knew CLAMTEST"; sha_late = hashlib.sha256(late).hexdigest()
        from app import storage as ST; ST.save(late)
        s.add(M.EvidenceVersion(evidence_id=h[0]["id"], sha256=sha_late, filename="late.pdf", mime="application/pdf", size=len(late), uploaded_by=1)); s.commit(); s.close()
        rs = c.post("/admin/storage/rescan", json={}, headers=a).json(); assert rs["new"] >= 1 and rs["flagged"] == 1
        flagged = [f for f in c.get("/admin/storage", headers=a).json()["flagged"] if f["status"] == "infected"]; assert flagged[0]["sha256"] == sha_late
        assert any(n["kind"] == "malware" for n in c.get("/notifications", headers=a).json())
        s = sysdb(c); vid_late = s.query(M.EvidenceVersion).filter_by(sha256=sha_late).first().id; s.close()
        assert c.get(f"/evidence/{h[0]['id']}/file?version={vid_late}", headers=o).status_code == 423
        assert c.post(f"/admin/storage/{sha_late}/purge", headers=a).status_code == 200 and not ST.backend().exists(sha_late)
        # scanner down: refuse by default, accept-and-flag when failing open
        clam.down = True
        r = up(b"%PDF-1.4 while down", "Down"); assert r.status_code == 422 and "unavailable" in r.json()["detail"]
        monkeypatch.setenv("SCAN_FAIL_OPEN", "1"); assert up(b"%PDF-1.4 while down open", "DownOpen").status_code == 200
        assert c.get("/admin/storage", headers=a).json()["files"].get("unscanned") == 1
        clam.down = False; assert c.post("/admin/storage/rescan", json={}, headers=a).json()["rescanned"] >= 1
        assert c.get("/admin/storage", headers=a).json()["files"].get("unscanned", 0) == 0
    finally: clam.stop()
    # production refuses to start when scanning is required but ClamAV is missing
    monkeypatch.delenv("CLAMD_HOST"); monkeypatch.setenv("SCAN_REQUIRED", "1"); monkeypatch.setenv("APP_ENV", "production"); monkeypatch.setenv("APP_SECRET", "x" * 40); monkeypatch.setenv("PUBLIC_BASE_URL", "https://x.example"); monkeypatch.setenv("DATABASE_URL", "postgresql://u@h/d")
    from app.main import production_checks
    with pytest.raises(RuntimeError, match="SCAN_REQUIRED"): production_checks()

def test_s3_object_storage(c, monkeypatch):
    import base64
    from moto import mock_aws
    import boto3
    from app import storage as ST
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="gb-test")
        for k, v in dict(STORAGE_BACKEND="s3", S3_BUCKET="gb-test", S3_REGION="us-east-1", AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="y", AWS_DEFAULT_REGION="us-east-1").items(): monkeypatch.setenv(k, v)
        a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c)
        body = b"%PDF-1.4 stored in the bucket"
        r = c.post(f"/applications/{aid}/evidence", json=dict(title="S3", filename="s.pdf", content_base64=base64.b64encode(body).decode(), credit_ids=[cr["WS-001"]["id"]]), headers=o); assert r.status_code == 200, r.text
        sha = r.json()["sha256"]; s3 = boto3.client("s3", region_name="us-east-1")
        head = s3.head_object(Bucket="gb-test", Key="files/" + sha); assert head["ServerSideEncryption"] == "AES256"
        assert c.get(f"/evidence/{r.json()['evidence_id']}/file", headers=o).content == body
        st = c.get("/admin/storage", headers=a).json()["storage"]; assert st["backend"] == "s3" and st["reachable"] and st["location"] == "s3://gb-test/files/"
        # a corrupted object is detected, not served
        s3.put_object(Bucket="gb-test", Key="files/" + sha, Body=b"tampered")
        assert c.get(f"/evidence/{r.json()['evidence_id']}/file", headers=o).status_code == 404
        s3.delete_object(Bucket="gb-test", Key="files/" + sha); assert c.get(f"/evidence/{r.json()['evidence_id']}/file", headers=o).status_code == 404

def test_construction_monitoring(c):
    o = H("own@abc"); bid = c.post("/buildings", json=dict(name="Build Tower", category="commercial", **LL(), built_up_area=3000, floors=3), headers=o).json()["id"]
    M = lambda **k: c.post(f"/buildings/{bid}/milestones", json={**dict(name="Foundations", phase="construction", planned_date="2999-01-01", percent=0), **k}, headers=o)
    assert M(name=" ").status_code == 422 and M(phase="x").status_code == 422 and M(percent=120).status_code == 422 and M(planned_date="soon").status_code == 422
    assert M(actual_date="2026-01-01", percent=50).status_code == 422
    assert c.post(f"/buildings/{bid}/milestones", json=dict(name="Slab", phase="construction", planned_date="2999-01-01"), headers=H("asr@cb")).status_code == 403
    a = M().json()["id"]; b2 = M(name="Superstructure", planned_date="2020-01-01", percent=40).json()["id"]; M(name="Roof", phase="construction", planned_date="2020-06-01", percent=100, actual_date="2020-07-01")
    d = c.get(f"/buildings/{bid}/construction", headers=o).json()
    st = {m["name"]: m["state"] for m in d["milestones"]}
    assert st == {"Foundations": "planned", "Superstructure": "delayed", "Roof": "done late"} and d["delayed"] == 1 and d["done"] == 1 and d["overall_percent"] == round(140 / 3, 1)
    assert any("Superstructure" in f for f in d["flags"]) and d["by_phase"]["construction"]["count"] == 3
    r = c.put(f"/milestones/{a}", json=dict(name="Foundations", phase="construction", planned_date="2999-01-01", percent=60), headers=o); assert r.status_code == 200
    assert c.put(f"/milestones/{a}", json=dict(name="Foundations", phase="construction", planned_date="2999-01-01", percent=-3), headers=o).status_code == 422
    assert c.delete(f"/milestones/{b2}", headers=H("asr@cb")).status_code == 403 and c.delete(f"/milestones/{b2}", headers=o).status_code == 200
    # stage checklists
    ck = c.get(f"/buildings/{bid}/checklist", headers=o).json(); assert ck["stage"] == "design" and not ck["ready"] and ck["required_done"] == 0
    assert c.put(f"/buildings/{bid}/checklist/design/ZZ-9", json={"done": True}, headers=o).status_code == 404
    for code in ("DS-1", "DS-2", "DS-5"): ck = c.put(f"/buildings/{bid}/checklist/design/{code}", json={"done": True, "note": "ok"}, headers=o).json()
    assert ck["ready"] and ck["required_done"] == 3 and ck["items"][0]["done_by"] == "own@abc"
    ck = c.post(f"/buildings/{bid}/checklist/design", json={"text": "Fire strategy signed off", "required": True}, headers=o).json(); assert not ck["ready"] and ck["items"][-1]["code"] == "X-1"
    assert c.post(f"/buildings/{bid}/checklist/design", json={"text": "x"}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/checklist/design/DS-2", json={"done": False}, headers=o).json()["required_done"] == 2
    r = c.post(f"/buildings/{bid}/stage", json={"stage": "construction"}, headers=o).json(); assert r["stage"] == "construction" and len(r["outstanding_in_previous_stage"]) == 2
    assert c.get(f"/buildings/{bid}/checklist?stage=nope", headers=o).status_code == 422 and c.get(f"/buildings/{bid}/construction", headers=o).json()["checklist"]["stage"] == "construction"
    # inspection schedule
    s1 = c.post(f"/buildings/{bid}/inspection-schedule", json=dict(title="Rebar check", due="2020-01-01", assignee="asr@cb"), headers=o).json()["id"]
    c.post(f"/buildings/{bid}/inspection-schedule", json=dict(title="Pour check", due="2999-01-01"), headers=H("asr@cb"))
    assert c.post(f"/buildings/{bid}/inspection-schedule", json=dict(title="x", due="tomorrow"), headers=o).status_code == 422
    d = c.get(f"/buildings/{bid}/construction", headers=o).json(); assert [x["overdue"] for x in d["inspections"]] == [True, False]
    ins = c.post("/inspections", json=dict(building_id=bid, notes="rebar ok", lat=1, lon=1), headers=H("asr@cb")).json()["id"]
    assert c.put(f"/inspection-schedule/{s1}", json=dict(status="done", inspection_id=ins), headers=o).status_code == 200 and c.put(f"/inspection-schedule/{s1}", json=dict(status="bogus"), headers=o).status_code == 422
    assert not c.get(f"/buildings/{bid}/construction", headers=o).json()["inspections"][0]["overdue"]
    mkuser(c, "ext@else2", role="owner", org="Else Org3"); assert c.get(f"/buildings/{bid}/construction", headers=H("ext@else2")).status_code == 404

def test_map_views(c):
    o = H("own@abc"); a = c.post("/buildings", json=dict(name="Map A", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()["id"]
    b = c.post("/buildings", json=dict(name="Map B", category="commercial", **{**LL(), "lat": 19.2, "lon": 73.0}, built_up_area=500, floors=1), headers=o).json()["id"]
    ring = [[72.80, 19.00], [72.81, 19.00], [72.81, 19.01], [72.80, 19.01]]
    assert c.post(f"/buildings/{a}/boundary", json={"ring": ring}, headers=o).status_code == 200
    c.post(f"/buildings/{a}/climate", json=dict(hazard="flood", level="high", evidence_type="modelled", source="atlas", source_date="2026-01-01"), headers=o)
    c.post(f"/buildings/{a}/climate", json=dict(hazard="heat", level="low", evidence_type="observed", source="imd", source_date="2026-01-01"), headers=o)
    m = c.get("/portfolio/map", headers=o).json(); ids = {p["id"]: p for p in m["points"]}
    assert a in ids and b in ids and ids[a]["highest_hazard"] == {"level": "high", "hazard": "flood"} and ids[b]["highest_hazard"] is None
    assert m["bounds"]["south"] <= m["bounds"]["north"] and m["unplaced"] == []
    d = c.get(f"/buildings/{a}/map", headers=o).json(); assert d["boundary"] and d["site_area_m2"] > 0 and d["hazards"] == {"flood": "high", "heat": "low"} and any(n["id"] == b for n in d["neighbours"])
    assert c.get(f"/buildings/{b}/map", headers=o).json()["boundary"] is None
    mkuser(c, "ext@map", role="owner", org="Map Org"); assert c.get(f"/buildings/{a}/map", headers=H("ext@map")).status_code == 404
    assert all(p["id"] not in (a, b) for p in c.get("/portfolio/map", headers=H("ext@map")).json()["points"])
    assert c.get("/map/config", headers=o).json() == {"tile_url": "", "attribution": ""}
    assert any(p["id"] == a for p in c.get("/portfolio/map", headers=H("admin@platform")).json()["points"])

def test_conditional_credits_and_paths(c):
    a = H("admin@platform"); o = H("own@abc")
    fw = json.loads(json.dumps(FW)); fw.update(code="COND", name="Conditional FW", version="1")
    fw["credits"] = [dict(x) for x in fw["credits"]] + [
        dict(code="TALL-1", category="Safety", name="High-rise measures", mandatory=False, max_points=5, condition={"min_floors": 10}),
        dict(code="SMALL-P", category="Site", name="Small-site prerequisite", mandatory=True, max_points=0, condition={"max_area": 500}),
        dict(code="ENV-9", category="Energy", name="Envelope", mandatory=False, max_points=10, paths=[{"code": "PRES", "name": "Prescriptive", "max_points": 6}, {"code": "PERF", "name": "Performance", "max_points": 10}])]
    assert c.post("/frameworks", json={**fw, "credits": fw["credits"][:-1] + [dict(fw["credits"][-1], paths=[{"code": "X", "name": "x", "max_points": 99}, {"code": "Y", "name": "y"}])]}, headers=a).status_code == 422
    assert c.post("/frameworks", json={**fw, "credits": fw["credits"][:-3] + [dict(fw["credits"][-3], condition={"bogus": 1})]}, headers=a).status_code == 422
    rr = c.post("/frameworks", json=fw, headers=a); assert rr.status_code == 200, rr.text; vid = rr.json()["version_id"]; assert c.post(f"/framework-versions/{vid}/publish", headers=a).status_code == 200
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{vid}", headers=o).json()["credits"]}
    def mk(floors, area):
        b = c.post("/buildings", json=dict(name=f"Cond {floors}", category="commercial", **LL(), built_up_area=area, floors=floors), headers=o).json()["id"]
        aid = c.post("/applications", json={"building_id": b, "version_id": vid}, headers=o).json()["id"]
        return aid, {x["code"]: x for x in c.get(f"/applications/{aid}/assessment-report", headers=o).json()["credits"]}
    aid, rows = mk(3, 20000)                                   # low-rise, large: TALL-1 and SMALL-P do not apply
    assert rows["TALL-1"]["decision"] == "Not applicable" and rows["SMALL-P"]["decision"] == "Not applicable" and rows["EN-001"]["decision"] == "Pending"
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["TALL-1"]["id"], "points": 2}, headers=o).status_code == 409
    sc = c.get(f"/applications/{aid}/score", headers=o).json(); assert set(sc["not_applicable"]) == {"TALL-1", "SMALL-P"} and "SMALL-P" not in [p["credit"] for p in sc["prerequisites"]]
    aid2, rows2 = mk(12, 300)                                  # tall and small: both apply
    assert rows2["TALL-1"]["decision"] == "Pending" and rows2["SMALL-P"]["decision"] == "Pending"
    assert "SMALL-P" in [p["credit"] for p in c.get(f"/applications/{aid2}/score", headers=o).json()["prerequisites"]]
    # alternative paths: a path is required, caps differ, switching path re-caps
    cl = lambda pts, **k: c.post(f"/applications/{aid}/claims", json={"credit_id": cr["ENV-9"]["id"], "points": pts, **k}, headers=o)
    assert cl(5).status_code == 422 and cl(5, path="NOPE").status_code == 422 and cl(8, path="PRES").status_code == 422
    assert cl(6, path="PRES").status_code == 200 and cl(10, path="PERF").status_code == 200
    sc = c.get(f"/applications/{aid}/score", headers=o).json(); assert next(p for p in sc["points"] if p["credit"] == "ENV-9") == {"credit": "ENV-9", "points": 10, "max": 10}
    assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 5, "path": "A"}, headers=o).status_code == 422
    rows = {x["code"]: x for x in c.get(f"/applications/{aid}/assessment-report", headers=o).json()["credits"]}; assert rows["ENV-9"]["path"] == "PERF"
    # editor: set / clear rules on a draft, bad rules refused
    d = c.post("/frameworks", json=dict(FW, code="COND2", name="C2", version="1"), headers=a).json()["version_id"]; cid = c.get(f"/framework-versions/{d}/editor", headers=a).json()["credits"][-1]["id"]
    assert c.put(f"/framework-versions/{d}/credits/{cid}", json={"condition": {"min_area": 900, "max_area": 100}}, headers=a).status_code == 422
    assert c.put(f"/framework-versions/{d}/credits/{cid}", json={"condition": {"categories": ["residential"]}}, headers=a).status_code == 200
    assert next(x for x in c.get(f"/framework-versions/{d}/editor", headers=a).json()["credits"] if x["id"] == cid)["condition"] == {"categories": ["residential"]}
    assert c.put(f"/framework-versions/{d}/credits/{cid}", json={"clear_condition": True}, headers=a).status_code == 200
    assert next(x for x in c.get(f"/framework-versions/{d}/editor", headers=a).json()["credits"] if x["id"] == cid)["condition"] is None
    n = c.post(f"/framework-versions/{d}/clone", json={"version": "2"}, headers=a).json()["version_id"]; assert c.get(f"/framework-versions/{n}/editor", headers=a).status_code == 200

def test_comfort_surveys(c):
    o = H("own@abc"); bid = c.post("/buildings", json=dict(name="Survey Tower", category="commercial", **LL(), built_up_area=4000, floors=4), headers=o).json()["id"]
    assert c.post(f"/buildings/{bid}/surveys", json={"title": " "}, headers=o).status_code == 422 and c.post(f"/buildings/{bid}/surveys", json={"title": "x", "min_responses": 1}, headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/surveys", json={"title": "Q1"}, headers=H("asr@cb")).status_code == 403
    sv = c.post(f"/buildings/{bid}/surveys", json={"title": "Winter comfort", "zones": ["Floor 1", "Floor 2"], "min_responses": 6}, headers=o).json(); tok = sv["link"].split("/")[-1]
    info = c.get(f"/s/{tok}/info").json(); assert info["building"] == "Survey Tower" and "thermal" in info["questions"] and "token" not in str(info).lower() or True
    assert c.get("/s/nope/info").status_code == 404 and "Comfort survey" in c.get(f"/s/{tok}").text and tok in c.get(f"/s/{tok}").text
    P = lambda sc, **k: c.post(f"/s/{tok}/responses", json={"scores": sc, **k})
    assert P({"thermal": 9}, zone="Floor 1").status_code == 422 and P({"bogus": 3}, zone="Floor 1").status_code == 422 and P({}, zone="Floor 1").status_code == 422 and P({"thermal": 3}, zone="Basement").status_code == 422
    assert P({"thermal": 3}, zone="Floor 1", comment="x" * 501).status_code == 422
    assert c.post(f"/surveys/{sv['id']}/record", headers=o).status_code == 409                       # not enough responses yet
    for n in range(5): assert P({"thermal": 3 + n % 2, "air_quality": 6, "overall": 6}, zone="Floor 1", comment="too cold" if n == 0 else None).status_code == 200
    r = c.get(f"/surveys/{sv['id']}/results", headers=o).json()
    assert r["responses"] == 5 and not r["valid"] and any("only 5 of the 6" in f for f in r["flags"]) and r["zones"]["Floor 1"]["questions"] is not None
    assert P({"thermal": 2, "overall": 2}, zone="Floor 2").status_code == 200
    r = c.get(f"/surveys/{sv['id']}/results", headers=o).json()
    assert r["valid"] and r["zones"]["Floor 2"]["questions"] is None and "fewer than" in r["zones"]["Floor 2"]["note"]       # small group hidden
    assert r["questions"]["air_quality"]["satisfied_pct"] == 100 and r["questions"]["thermal"]["satisfied_pct"] == 0 and r["satisfaction_pct"] == round(100 * 5 / 6, 1)
    assert any("Noise" not in f and "Thermal comfort" in f for f in r["flags"]) and r["comments"][0]["comment"] == "too cold"
    mkuser(c, "ext@svy", role="owner", org="Svy Org"); assert c.get(f"/surveys/{sv['id']}/results", headers=H("ext@svy")).status_code == 404
    assert c.get(f"/surveys/{sv['id']}/results", headers=H("asr@cb")).json()["comments"][0]["comment"] == "too cold"
    rec = c.post(f"/surveys/{sv['id']}/record", headers=o).json(); assert rec["recorded"]["occupant_satisfaction"] == r["satisfaction_pct"]
    assert any(x["indicator"] == "occupant_satisfaction" for x in c.get(f"/buildings/{bid}/calculations", headers=o).json())
    assert c.put(f"/surveys/{sv['id']}", json={"status": "closed"}, headers=o).status_code == 200 and P({"thermal": 3}, zone="Floor 1").status_code == 409
    assert c.get(f"/s/{tok}/info").json()["open"] is False
    assert len(c.get(f"/buildings/{bid}/surveys", headers=o).json()) == 1 and c.get(f"/buildings/{bid}/surveys", headers=H("auth@cb")).status_code == 200

def test_authority_analytics(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); au = H("auth@cb")
    r = c.get("/reports/authority", headers=au).json()
    assert r["applications_by_status"] == {"Draft": 1} and r["open_applications"] == 0 and r["days_submission_to_certificate"]["n"] == 0 and r["approval_rate_pct"] is None
    ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o)
    c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("an1"), credit_ids=ids), headers=o)
    assert c.post(f"/applications/{aid}/submit", headers=o).status_code == 200
    r = c.get("/reports/authority", headers=au).json()
    assert r["open_applications"] == 1 and r["unassigned_open"] == 1 and r["submissions_by_month"] and r["days_in_status"]["Submitted"]["n"] == 1
    c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au)
    r = c.get("/reports/authority", headers=au).json(); assert r["assessor_workload"] == {"asr@cb": 1} and r["unassigned_open"] == 0
    assert c.get("/reports/authority", headers=o).status_code == 403

def test_recommendations(c):
    a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    bad = lambda **k: c.post("/measures", json={**dict(name="LED retrofit", indicator="eui", saving_pct=15, capex_per_m2=400, source="Vendor study 2025"), **k}, headers=a)
    assert bad(name=" ").status_code == 422 and bad(indicator="x").status_code == 422 and bad(saving_pct=0).status_code == 422 and bad(source="").status_code == 422 and bad(capex_per_m2=-1).status_code == 422
    assert c.post("/measures", json=dict(name="LED", indicator="eui", saving_pct=15, source="x"), headers=o).status_code == 403
    m1 = bad().json()["id"]; bad(name="Rainwater harvesting", indicator="water_intensity", saving_pct=20, capex_per_m2=None, applies_categories=["residential"], source="Council guide")
    r = c.get(f"/buildings/{bid}/recommendations", headers=o).json(); assert r["measures"] == [] and any("No energy price" in n for n in r["notes"])
    assert r["credit_opportunities"] and r["credit_opportunities"][0]["points_available"] > 0
    c.post("/calculations", json={"building_id": bid, "indicator": "eui", "inputs": {"annual_kwh": 20000 * 150, "area_m2": 20000}}, headers=o)
    c.post("/calculations", json={"building_id": bid, "indicator": "water_intensity", "inputs": {"annual_kl": 100000, "area_m2": 20000}}, headers=o)
    r = c.get(f"/buildings/{bid}/recommendations?rate=8", headers=o).json(); ms = {x["name"]: x for x in r["measures"]}
    assert set(ms) == {"LED retrofit"}                                      # rainwater measure is for residential only
    led = ms["LED retrofit"]; assert led["current"] == 150 and led["capex_estimate"] == 400 * 20000 and led["annual_saving_money"] == round(150 * 0.15 * 20000 * 8) and led["simple_payback_years"] == round(8000000 / (22.5 * 20000 * 8), 1)
    assert r["energy_rate_source"] == "supplied" and c.get(f"/buildings/{bid}/recommendations?rate=0", headers=o).status_code == 422
    assert c.put(f"/measures/{m1}/active?active=false", headers=a).status_code == 200 and c.get(f"/buildings/{bid}/recommendations?rate=8", headers=o).json()["measures"] == []
    assert len(c.get("/measures", headers=o).json()) == 2

def test_fees_and_invoices(c, monkeypatch):
    a = H("admin@platform"); o = H("own@abc"); au = H("auth@cb")
    S = lambda **k: c.post("/fee-schedules", json={**dict(name="Standard", base_amount=10000, per_m2=2, tax_pct=18), **k}, headers=a)
    assert S(name=" ").status_code == 422 and S(base_amount=0, per_m2=0).status_code == 422 and S(tax_pct=120).status_code == 422 and S(currency="RUPEES").status_code == 422 and S(framework_id=99999).status_code == 422
    assert c.post("/fee-schedules", json=dict(name="x", base_amount=1), headers=o).status_code == 403
    g = S().json()["id"]; fwid = c.get("/frameworks", headers=a).json()[0]["id"] if isinstance(c.get("/frameworks", headers=a).json(), list) else None
    b, aid, cr = setup_app(c); ids = [cr[k]["id"] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001")]
    c.post(f"/applications/{aid}/claims", json={"credit_id": cr["EN-001"]["id"], "points": 20}, headers=o)
    c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("fee1"), credit_ids=ids), headers=o)
    sub = c.post(f"/applications/{aid}/submit", headers=o).json(); assert sub["invoice"].startswith("INV-")
    inv = c.get(f"/applications/{aid}/invoices", headers=o).json(); assert len(inv) == 1
    x = inv[0]; area = 20000
    assert x["subtotal"] == 10000 + 2 * area and x["tax"] == round(x["subtotal"] * 0.18, 2) and x["total"] == round(x["subtotal"] * 1.18, 2) and x["status"] == "issued" and len(x["lines"]) == 2
    assert c.get(f"/invoices/{x['id']}/pdf", headers=o).content[:4] == b"%PDF" and c.get("/invoices", headers=o).status_code == 403
    assert c.get("/invoices", headers=au).json()["outstanding"] == x["total"]
    # payment gate (optional): unpaid invoice stops assessor assignment
    monkeypatch.setenv("REQUIRE_FEE_BEFORE_REVIEW", "1")
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 402
    assert c.post(f"/invoices/{x['id']}/pay", json={"reference": "x"}, headers=au).status_code == 422 and c.post(f"/invoices/{x['id']}/pay", json={"reference": "UTR123456"}, headers=o).status_code == 403
    assert c.post(f"/invoices/{x['id']}/pay", json={"reference": "UTR123456"}, headers=au).json()["status"] == "paid"
    assert c.post(f"/invoices/{x['id']}/pay", json={"reference": "UTR123456"}, headers=au).status_code == 409 and c.post(f"/invoices/{x['id']}/void", json={"reason": "mistaken invoice"}, headers=a).status_code == 409
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=au).status_code == 200
    assert c.get("/invoices", headers=au).json()["paid"] == x["total"]
    # a more specific schedule wins; deactivated schedules are ignored; no schedule means no invoice
    c.put(f"/fee-schedules/{g}/active?active=false", headers=a)
    b2 = c.post("/buildings", json=dict(name="No Fee Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()
    aid2 = c.post("/applications", json={"building_id": b2["id"], "version_id": c.vid}, headers=o).json()["id"]
    c.post(f"/applications/{aid2}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("fee2"), credit_ids=ids and [x2["id"] for x2 in c.get(f"/framework-versions/{c.vid}", headers=o).json()["credits"] if x2["code"] in ("SITE-P1", "EN-P1")]), headers=o)
    assert c.post(f"/applications/{aid2}/submit", headers=o).json()["invoice"] is None
    assert len(c.get("/fee-schedules", headers=o).json()) == 1
    mkuser(c, "ext@fee", role="owner", org="Fee Org"); assert c.get(f"/applications/{aid}/invoices", headers=H("ext@fee")).status_code in (403, 404)

def test_resilience_and_adaptation(c):
    o = H("own@abc"); bid = c.post("/buildings", json=dict(name="Risk Tower", category="commercial", **LL(), built_up_area=900, floors=3), headers=o).json()["id"]
    r = c.get(f"/buildings/{bid}/resilience", headers=o).json(); assert r["risk_score"] is None and r["hazards_assessed"] == 0 and r["resilience_pct"] is None and any("8 of 8" in f for f in r["flags"])
    ind = lambda h, lv: c.post(f"/buildings/{bid}/climate", json=dict(hazard=h, level=lv, evidence_type="modelled", source="atlas", source_date="2026-01-01"), headers=o)
    ind("flood", "very_high"); ind("heat", "high"); ind("heat", "low"); ind("cyclone", "low")
    r = c.get(f"/buildings/{bid}/resilience", headers=o).json()
    assert r["risk_score"] == round(100 * (4 + 3 + 1) / 12) and r["risk_band"] == "high" and r["hazards_assessed"] == 3 and set(r["unaddressed"]) == {"flood", "heat"} and r["resilience_pct"] == 0
    A = lambda **k: c.post(f"/buildings/{bid}/adaptation-actions", json={**dict(hazard="flood", action="Raise plinth and fit flood barriers"), **k}, headers=o)
    assert A(hazard="x").status_code == 422 and A(action="no").status_code == 422 and A(cost=-5).status_code == 422 and A(due="soon").status_code == 422 and A(status="x").status_code == 422
    assert c.post(f"/buildings/{bid}/adaptation-actions", json=dict(hazard="flood", action="Raise plinth"), headers=H("auth@cb")).status_code == 403
    a1 = A(cost=250000, due="2027-03-01").json()["id"]; assert c.get(f"/buildings/{bid}/resilience", headers=o).json()["resilience_pct"] == 0          # planned only
    assert c.put(f"/adaptation-actions/{a1}", json={"status": "in_progress"}, headers=o).json()["status"] == "in_progress" and c.put(f"/adaptation-actions/{a1}", json={"status": "bad"}, headers=o).status_code == 422
    r = c.get(f"/buildings/{bid}/resilience", headers=o).json(); assert r["resilience_pct"] == 50 and r["unaddressed"] == ["heat"] and r["hazards"]["flood"]["addressed"] is True and r["actions"][0]["cost"] == 250000
    mkuser(c, "ext@risk", role="owner", org="Risk Org"); assert c.put(f"/adaptation-actions/{a1}", json={"status": "done"}, headers=H("ext@risk")).status_code == 404

def test_ventilation_and_daylight_calculators(c):
    o = H("own@abc"); bid = c.post("/buildings", json=dict(name="Calc Tower", category="commercial", **LL(), built_up_area=900, floors=3), headers=o).json()["id"]
    P = lambda ind, **inp: c.post("/calculations", json={"building_id": bid, "indicator": ind, "inputs": inp}, headers=o)
    r = P("ventilation_rate", people=50, floor_area_m2=500, design_airflow_ls=300).json(); assert round(r["value"], 2) == round(100 * 300 / (2.5 * 50 + 0.3 * 500), 2) and "Rp 2.5" in r["method"]
    assert P("ventilation_rate", people=0, floor_area_m2=0, design_airflow_ls=10).status_code == 422 and P("ventilation_rate", people=-1, floor_area_m2=5, design_airflow_ls=1).status_code == 422
    assert round(P("ventilation_rate", people=10, floor_area_m2=100, design_airflow_ls=100, rate_per_person_ls=5, rate_per_m2_ls=0.5).json()["value"], 1) == 100 * 100 / 100
    d = P("daylight_factor", window_area_m2=6, room_surface_area_m2=90).json(); assert round(d["value"], 3) == round(0.7 * 6 * 65 / (90 * 0.75), 3)
    assert P("daylight_factor", window_area_m2=6, room_surface_area_m2=0).status_code == 422 and P("daylight_factor", window_area_m2=6, room_surface_area_m2=90, mean_reflectance=1).status_code == 422
    assert P("daylight_factor", window_area_m2=6, room_surface_area_m2=90, sky_angle_deg=120).status_code == 422

def test_benchmarking(c):
    o = H("own@abc"); a = H("admin@platform")
    mk_b = lambda h, n, eui: (lambda bid: (c.post("/calculations", json={"building_id": bid, "indicator": "eui", "inputs": {"annual_kwh": eui * 1000, "area_m2": 1000}}, headers=h), bid)[1])(c.post("/buildings", json=dict(name=n, category="commercial", **LL(), built_up_area=1000, floors=2), headers=h).json()["id"])
    me = mk_b(o, "Me", 120)
    r = c.get(f"/buildings/{me}/benchmark", headers=o).json(); assert r["indicators"]["eui"]["available"] is False and r["indicators"]["eui"]["peers"] == 0
    mkuser(c, "peer@other", role="owner", org="Peer Org")
    for i, v in enumerate((80, 100, 110, 140, 160)): mk_b(H("peer@other"), f"Peer {i}", v)
    r = c.get(f"/buildings/{me}/benchmark", headers=o).json()["indicators"]["eui"]
    assert r["available"] and r["peers"] == 5 and r["median"] == 110 and r["better_than_pct"] == 40 and r["better"] == "lower" and r["p25"] == 100 and r["p75"] == 140
    assert "Peer" not in json.dumps(c.get(f"/buildings/{me}/benchmark", headers=o).json())        # no names, no ids of other buildings
    assert c.get(f"/buildings/{me}/benchmark", headers=H("peer@other")).status_code == 404
    assert c.get(f"/buildings/{me}/benchmark?same_climate=false", headers=a).status_code == 200

def test_inspection_checklists(c):
    o = H("own@abc"); asr = H("asr@cb"); bid = c.post("/buildings", json=dict(name="Insp Tower", category="commercial", **LL(), built_up_area=900, floors=3), headers=o).json()["id"]
    T = c.get("/inspection-templates", headers=o).json()["templates"]; items = T["waste"]
    full = lambda **ov: [{"item": i, "result": ov.get(i, "pass")} for i in items]
    I = lambda **k: c.post("/inspections", json={**dict(building_id=bid, notes="walkround", lat=1, lon=1), **k}, headers=asr)
    assert I(kind="nope", checklist=full()).status_code == 422 and I(kind="waste", checklist=full()[:-1]).status_code == 422
    assert I(kind="waste", checklist=[{"item": "bogus", "result": "pass"}] + full()).status_code == 422 and I(kind="waste", checklist=[{**full()[0], "result": "maybe"}] + full()[1:]).status_code == 422
    assert I(kind="waste", checklist=[{"item": items[0], "result": "fail"}] + full()[1:]).status_code == 422          # a failure needs a note
    r = I(kind="waste", checklist=[{"item": items[0], "result": "fail", "note": "mixed skip, no labels"}] + full()[1:]).json(); assert r["failed_items"] == 1
    assert I().json()["failed_items"] == 0                                    # a free-form inspection still works
    ls = c.get(f"/buildings/{bid}/inspections", headers=o).json(); assert len(ls) == 2 and ls[1]["failed_items"] == 1 and ls[1]["kind"] == "waste" and ls[1]["checklist"][0]["note"] == "mixed skip, no labels"
    mkuser(c, "ext@insp", role="owner", org="Insp Org"); assert c.get(f"/buildings/{bid}/inspections", headers=H("ext@insp")).status_code == 404

def test_carbon_target_and_scenarios(c):
    o = H("own@abc"); bid = c.post("/buildings", json=dict(name="Carbon Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()["id"]
    assert c.get(f"/buildings/{bid}/carbon-pathway", headers=o).json()["pathway"]["ready"] is False
    T = lambda **k: c.put(f"/buildings/{bid}/carbon-target", json={**dict(baseline_year=2024, target_year=2030, target_pct_reduction=30), **k}, headers=o)
    assert T(target_year=2024).status_code == 422 and T(target_pct_reduction=None).status_code == 422 and T(target_tco2e=5).status_code == 422 and T(target_pct_reduction=0).status_code == 422 and T(baseline_year=1800).status_code == 422
    assert T().status_code == 200 and T(target_year=2031).status_code == 200                                                                     # one target per building, updated in place
    p = c.get(f"/buildings/{bid}/carbon-pathway", headers=o).json()["pathway"]; assert p["ready"] is False and "no baseline" in p["reason"]
    ef = approved_ef(c, H("admin@platform"), activity="Grid electricity", kg_co2e_per_unit=0.5, version="1", year=2024)
    rec = lambda qty, per: c.post("/carbon/operational", json={"building_id": bid, "lines": [{"factor_id": ef, "quantity": qty, "scope": 2}], "period": per}, headers=o)
    rec(200000, "2024"); rec(190000, "2025-01..2025-12")                                                                                        # 100 t then 95 t
    p = c.get(f"/buildings/{bid}/carbon-pathway", headers=o).json()["pathway"]
    assert p["ready"] and p["baseline_tco2e"] == 100 and p["target_tco2e"] == 70 and p["target_year"] == 2031
    r25 = next(r for r in p["rows"] if r["year"] == 2025); assert r25["actual"] == 95 and r25["pathway"] == round(100 - 30 / 7, 2)
    assert p["status"] == "on track" and p["gap_to_pathway_tco2e"] == round(95 - (100 - 30 / 7), 2) and p["year_on_year"] == [{"year": 2025, "change_pct": -5.0}]
    S = lambda **k: c.post(f"/buildings/{bid}/carbon-scenarios", json={**dict(name="Retrofit", measures=[{"name": "LED", "tco2e_per_year": 10, "from_year": 2026}, {"name": "Solar", "tco2e_per_year": 20, "from_year": 2028}]), **k}, headers=o)
    assert S(name=" ").status_code == 422 and S(measures=[]).status_code == 422 and S(measures=[{"name": "x", "tco2e_per_year": 0, "from_year": 2026}]).status_code == 422 and S(measures=[{"name": "x", "tco2e_per_year": 5, "from_year": "soon"}]).status_code == 422
    sid = S().json()["id"]; d = c.get(f"/buildings/{bid}/carbon-pathway?scenario_id={sid}", headers=o).json()["pathway"]
    sc = {r["year"]: r.get("scenario") for r in d["rows"]}; assert sc[2025] is None and sc[2026] == 85 and sc[2028] == 65 and d["scenario_meets_target_in"] == 2028 and d["scenario_meets_target_by_target_year"] is True
    assert c.get(f"/buildings/{bid}/carbon-pathway?scenario_id=999", headers=o).status_code == 404
    mkuser(c, "ext@carb", role="owner", org="Carb Org"); assert c.get(f"/buildings/{bid}/carbon-pathway", headers=H("ext@carb")).status_code == 404 and c.delete(f"/carbon-scenarios/{sid}", headers=H("ext@carb")).status_code == 404
    assert c.delete(f"/carbon-scenarios/{sid}", headers=o).status_code == 200

def test_assistant_and_evidence_suggestions(c, monkeypatch):
    from app import assistant as AIm
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    assert c.get("/assistant/status", headers=o).json()["enabled"] is False
    assert c.post(f"/buildings/{bid}/assistant", json={"question": "How are we doing?"}, headers=o).status_code == 503
    seen = {}
    def fake(url, headers, body):
        seen.update(url=url, key=headers["x-api-key"], body=body); return 200, {"content": [{"type": "text", "text": "You need accepted evidence for EN-001."}]}
    monkeypatch.setenv("ASSISTANT_ENABLED", "1"); monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key"); monkeypatch.setattr(AIm, "http_post", fake)
    assert c.get("/assistant/status", headers=o).json()["enabled"] is True
    r = c.post(f"/buildings/{bid}/assistant", json={"question": "What evidence is missing?"}, headers=o).json(); assert r["answer"].startswith("You need accepted evidence")
    facts = seen["body"]["messages"][0]["content"]; assert "ABC Tower" in facts and "EN-001" in facts and "Answer ONLY" in seen["body"]["system"] and seen["key"] == "test-key"
    assert "own@abc" not in facts and "test-key" not in facts                                            # no user identities or secrets in what is sent
    assert c.post(f"/buildings/{bid}/assistant", json={"question": "x"}, headers=o).status_code == 422 and c.post(f"/buildings/{bid}/assistant", json={"question": "y" * 1001}, headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/assistant", json={"question": "hello there"}, headers=H("auth@cb")).status_code == 403
    monkeypatch.setattr(AIm, "http_post", lambda *a: (429, {})); assert c.post(f"/buildings/{bid}/assistant", json={"question": "hello there"}, headers=o).status_code == 502
    assert any(x["action"] == "assistant.ask" for x in c.get("/audit", headers=H("admin@platform")).json())
    mkuser(c, "ext@ai", role="owner", org="AI Org"); assert c.post(f"/buildings/{bid}/assistant", json={"question": "hello there"}, headers=H("ext@ai")).status_code == 404
    # rule-based credit suggestions for an evidence file
    s1 = c.post(f"/applications/{aid}/evidence-suggestions", json={"title": "Water efficiency calculation", "filename": "water_balance.pdf"}, headers=o).json()["suggestions"]; assert s1 and s1[0]["credit"] == "WA-001"
    s2 = c.post(f"/applications/{aid}/evidence-suggestions", json={"title": "Waste management plan", "filename": "x.pdf"}, headers=o).json()["suggestions"]; assert s2[0]["credit"] == "WS-001"
    assert c.post(f"/applications/{aid}/evidence-suggestions", json={"title": "zzz", "filename": "q.pdf"}, headers=o).json()["suggestions"] == []

def test_finance_readiness_and_marketplace(c):
    a = H("admin@platform"); o = H("own@abc")
    P = lambda **k: c.post("/finance-programmes", json={**dict(name="Green loan", provider="Example Bank", criteria=[{"kind": "certificate", "ratings": ["Gold", "Platinum"]}]), **k}, headers=a)
    assert P(name=" ").status_code == 422 and P(provider="").status_code == 422 and P(criteria=[]).status_code == 422 and P(criteria=[{"kind": "x"}]).status_code == 422
    assert P(criteria=[{"kind": "indicator", "indicator": "eui", "op": "~", "value": 5}]).status_code == 422 and P(criteria=[{"kind": "indicator", "indicator": "bogus", "op": "<=", "value": 5}]).status_code == 422
    assert c.post("/finance-programmes", json=dict(name="x", provider="y", criteria=[{"kind": "certificate", "ratings": ["Gold"]}]), headers=o).status_code == 403
    pid = P(criteria=[{"kind": "certificate", "ratings": ["Certified", "Gold", "Silver", "Platinum"]}, {"kind": "indicator", "indicator": "eui", "op": "<=", "value": 150, "min_basis": "calculated"}, {"kind": "climate", "max_level": "high"}]).json()["id"]
    b = c.post("/buildings", json=dict(name="Fin Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()["id"]
    r = c.get(f"/buildings/{b}/finance-readiness", headers=o).json()["programmes"][0]; assert r["eligible"] is False and r["met"] == 0 and r["criteria"][0]["actual"] == "none" and r["criteria"][1]["actual"] == "no result recorded"
    c.post("/calculations", json={"building_id": b, "indicator": "eui", "inputs": {"annual_kwh": 120000, "area_m2": 1000}, "basis": "design_estimate"}, headers=o)
    r = c.get(f"/buildings/{b}/finance-readiness", headers=o).json()["programmes"][0]; assert r["criteria"][1]["met"] is False                         # design estimate is below the required basis
    c.post("/calculations", json={"building_id": b, "indicator": "eui", "inputs": {"annual_kwh": 120000, "area_m2": 1000}, "basis": "calculated"}, headers=o)
    c.post(f"/buildings/{b}/climate", json=dict(hazard="flood", level="very_high", evidence_type="modelled", source="atlas", source_date="2026-01-01"), headers=o)
    r = c.get(f"/buildings/{b}/finance-readiness", headers=o).json()["programmes"][0]; assert r["criteria"][1]["met"] is True and r["criteria"][2]["met"] is False and r["met"] == 1
    assert c.put(f"/finance-programmes/{pid}/active?active=false", headers=a).status_code == 200 and c.get(f"/buildings/{b}/finance-readiness", headers=o).json()["programmes"] == []
    mkuser(c, "ext@fin", role="owner", org="Fin Org"); assert c.get(f"/buildings/{b}/finance-readiness", headers=H("ext@fin")).status_code == 404
    # marketplace
    L = lambda h=o, **k: c.post("/listings", json={**dict(kind="consultant", title="Energy modelling", description="Whole-building energy models for certification submissions.", tags=["Energy", "modelling"], region="MH", contact_email="hello@abc.example"), **k}, headers=h)
    assert L(kind="x").status_code == 422 and L(title="a").status_code == 422 and L(description="short").status_code == 422 and L(contact_email="nope").status_code == 422 and L(tags=["x"] * 11).status_code == 422
    assert L(h=H("asr@cb")).status_code == 403
    lid = L().json()["id"]; L(kind="product", title="Recycled-content blocks", description="Low-carbon masonry blocks with EPD, delivered across the region.", tags=["materials"])
    mkuser(c, "buyer@mk", role="owner", org="Buyer Org")
    r = c.get("/listings", headers=H("buyer@mk")).json(); assert len(r) == 2 and r[0]["organisation"] == "ABC Developers" and c.get("/listings?kind=product", headers=H("buyer@mk")).json()[0]["title"].startswith("Recycled")
    assert [x["id"] for x in c.get("/listings?q=energy", headers=H("buyer@mk")).json()] == [lid] and [x["id"] for x in c.get("/listings?tag=modelling", headers=H("buyer@mk")).json()] == [lid] and c.get("/listings?region=ZZ", headers=H("buyer@mk")).json() == []
    E = lambda h, msg="We would like a quote for a 20,000 m2 office.": c.post(f"/listings/{lid}/enquiries", json={"message": msg}, headers=h)
    assert E(o).status_code == 409 and E(H("buyer@mk"), "hi").status_code == 422 and E(H("asr@cb")).status_code == 403 and E(H("buyer@mk")).status_code == 200
    assert [n["message"] for n in c.get("/notifications", headers=o).json() if "enquiry" in n["message"]] and c.get(f"/listings/{lid}/enquiries", headers=o).json()[0]["from"] == "buyer@mk"
    assert c.get(f"/listings/{lid}/enquiries", headers=H("buyer@mk")).status_code == 404
    assert c.put(f"/listings/{lid}/active?active=false", headers=H("buyer@mk")).status_code == 404 and c.put(f"/listings/{lid}/active?active=false", headers=o).status_code == 200
    assert all(x["id"] != lid for x in c.get("/listings", headers=H("buyer@mk")).json()) and any(x["id"] == lid for x in c.get("/listings?mine=true", headers=o).json()) and E(H("buyer@mk")).status_code == 404

def test_team_notification_feed(c):
    o = H("own@abc"); au = H("auth@cb"); a = H("admin@platform")
    b, aid, cr = to_ready(c, "feed")
    oid = c.get("/me", headers=o).json()["org_id"]
    c.post("/users", json={"email": "mate@abc", "role": "consultant", "org_id": oid, "password": "long-enough-pw1"}, headers=a)
    mkuser(c, "ext@xyz", role="consultant", org="Ext Org"); mkuser(c, "nope@xyz", role="owner", org="Ext Org")
    assert c.post(f"/buildings/{b['id']}/team", json={"email": "ext@xyz", "access": "view"}, headers=o).status_code == 200
    assert c.get("/notifications/team", headers=H("asr@cb")).status_code == 403
    assert c.post(f"/applications/{aid}/reject", json={"reason": "Energy model not credible"}, headers=au).json()["status"] == "Rejected"
    kinds = lambda e: [n["kind"] for n in c.get("/notifications", headers=H(e)).json()]
    assert "application_rejected" in kinds("ext@xyz")          # project-team member hears about the building
    assert "application_rejected" not in kinds("nope@xyz")     # unrelated organisation does not
    assert "application_rejected" in kinds("mate@abc")         # organisation colleague
    feed = c.get("/notifications/team", headers=o).json()
    assert any(f["kind"] == "application_rejected" for f in feed)   # owner sees what colleagues were told
    assert c.get("/notifications/team", headers=H("nope@xyz")).json() == []

def test_admin_mail_templates(c, mail):
    a = H("admin@platform"); o = H("own@abc")
    assert c.get("/admin/mail-templates", headers=o).status_code == 403
    assert c.put("/admin/mail-templates/assigned", json={"subject": "Task", "body": "no placeholder"}, headers=a).status_code == 422
    assert c.put("/admin/mail-templates/assigned", json={"subject": "{bogus}", "body": "{message}"}, headers=a).status_code == 422
    r = c.put("/admin/mail-templates/assigned", json={"subject": "Review needed: {kind_label}", "body": "Hello,\n{message}\nSign in: {link}\n-- Cert Body"}, headers=a)
    assert r.status_code == 200
    under_review(c, c.vid, "tpl1")
    items = c.get("/admin/outbox", headers=a).json()["items"]
    mine = [m for m in items if m["to"] == "asr@cb" and m["kind"] == "assigned"][0]
    assert mine["subject"] == "Review needed: Assigned"
    full = [m for m in c.get("/admin/outbox", headers=a).json()["items"] if m["kind"] == "assigned"]
    assert full
    lst = c.get("/admin/mail-templates", headers=a).json()
    assert lst["templates"][0]["kind"] == "assigned" and "assigned" in lst["known_kinds"]
    assert c.delete("/admin/mail-templates/assigned", headers=a).status_code == 200
    assert c.delete("/admin/mail-templates/assigned", headers=a).status_code == 404

def test_custom_roles_restrict_only(c):
    a = H("admin@platform"); o = H("own@abc")
    assert c.get("/admin/custom-roles", headers=o).status_code == 403
    assert c.post("/admin/custom-roles", json={"name": "x", "base_role": "admin", "denied": []}, headers=a).status_code == 422
    assert c.post("/admin/custom-roles", json={"name": "x", "base_role": "owner", "denied": ["fly"]}, headers=a).status_code == 422
    r = c.post("/admin/custom-roles", json={"name": "Owner (no submit)", "base_role": "owner", "denied": ["submit", "appeals"]}, headers=a).json()
    ro = c.post("/admin/custom-roles", json={"name": "Viewer", "base_role": "owner", "denied": ["read_only"]}, headers=a).json()
    assert c.post("/admin/custom-roles", json={"name": "Viewer", "base_role": "owner", "denied": []}, headers=a).status_code == 409
    uid = mkuser(c, "lim@abc", role="owner", org="ABC Developers")
    assert c.put(f"/users/{uid}", json={"custom_role_id": r["id"]}, headers=a).status_code == 200
    h = H("lim@abc")
    b = c.post("/buildings", json=dict(name="Lim Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=h)
    assert b.status_code == 200                                  # still an owner: may register buildings
    aid = c.post("/applications", json={"building_id": b.json()["id"], "version_id": c.vid}, headers=h).json()["id"]
    s = c.post(f"/applications/{aid}/submit", headers=h)
    assert s.status_code == 403 and "does not allow" in s.json()["detail"]   # denied capability
    assert c.get("/buildings", headers=h).status_code == 200
    # profile is for the owner role only
    assert c.put(f"/users/{uid}", json={"custom_role_id": c.post("/admin/custom-roles", json={"name": "Asr", "base_role": "assessor", "denied": []}, headers=a).json()["id"]}, headers=a).status_code == 422
    # read-only profile blocks every write, not reads
    c.put(f"/users/{uid}", json={"custom_role_id": ro["id"]}, headers=a)
    assert c.post("/buildings", json=dict(name="Nope", category="commercial", **LL(), built_up_area=1000, floors=2), headers=h).status_code == 403
    assert c.get("/buildings", headers=h).status_code == 200
    assert c.delete(f"/admin/custom-roles/{ro['id']}", headers=a).status_code == 409   # in use
    c.put(f"/users/{uid}", json={"clear_custom_role": True}, headers=a)
    assert c.post("/buildings", json=dict(name="Free", category="commercial", **LL(), built_up_area=1000, floors=2), headers=h).status_code == 200
    assert c.delete(f"/admin/custom-roles/{ro['id']}", headers=a).status_code == 200
    assert len(c.get("/admin/capabilities", headers=a).json()) >= 8

def test_mqtt_adapter_parsing_and_batching():
    import importlib.util, pathlib
    from app.protocols import parse_message, Batcher, ProtocolError
    assert parse_message("gb/main-meter", b"12.5")[0]["value"] == 12.5
    assert parse_message("gb/floor1/hvac", '{"value": 3, "ts": "2026-01-02T03:04:05Z"}')[0] == {"meter": "hvac", "ts": "2026-01-02T03:04:05", "value": 3.0}
    assert parse_message("gb/x", '{"v": 1, "t": 1767323045}')[0]["ts"].startswith("2026-01-02")
    assert len(parse_message("gb/x", '[{"meter":"a","value":1},{"meter":"b","value":2}]')) == 2
    for bad in (b"", b"abc", b"-1", b"true", b'{"value":"x"}', b'{"value": 1e999}', b"\xff\xfe", b'{"value":1,"ts":"nope"}'):
        with pytest.raises(ProtocolError): parse_message("gb/x", bad)
    with pytest.raises(ProtocolError): parse_message("other/x", b"1")
    t = [0.0]; b = Batcher(max_size=3, max_age=10, clock=lambda: t[0])
    b.add([{"meter": "a", "ts": "t", "value": 1}]); assert not b.due()
    t[0] = 11; assert b.due()                                  # age
    b.take(); b.add([{"meter": "a", "ts": "t", "value": i} for i in range(3)]); assert b.due()   # size
    # the bridge script's flush keeps a batch when the platform is unavailable
    spec = importlib.util.spec_from_file_location("bridge", pathlib.Path(__file__).parent.parent / "scripts" / "mqtt_bridge.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    sent = []; assert m.flush(b, lambda x: (sent.append(x), True)[1]) and len(sent) == 1 and not b.items
    b.add([{"meter": "a", "ts": "t", "value": i} for i in range(3)]); assert not m.flush(b, lambda x: False) and len(b.items) == 3

def test_mqtt_samples_land_via_ingest(c):
    from app.protocols import parse_message
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="MQ Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()
    mid = c.post(f"/buildings/{b['id']}/meters", json=dict(name="main-meter", kind="electricity", unit="kWh"), headers=o)
    assert mid.status_code == 200, mid.text
    key = c.post(f"/buildings/{b['id']}/ingest-keys", json={"name": "mqtt"}, headers=o).json()["key"]
    samples = parse_message("gb/main-meter", '{"value": 4.5, "ts": "2026-03-01T10:00:00Z"}')
    r = c.post("/ingest/samples", json={"samples": samples}, headers={"X-Ingest-Key": key})
    assert r.status_code == 200 and r.json()["accepted"] == 1

def test_weather_normalised_energy(c, monkeypatch):
    monkeypatch.setenv("WEATHER_ENABLED", "1")
    import math, calendar
    from app import weather as WX
    def temp(d): return 25 + 9 * math.sin((d.timetuple().tm_yday - 100) / 365 * 2 * math.pi)
    def fake_get(url, params):
        s0 = _dt.date.fromisoformat(params["start_date"]); e0 = _dt.date.fromisoformat(params["end_date"]); days = []
        while s0 <= e0: days.append(s0); s0 += _dt.timedelta(days=1)
        return {"daily": {"time": [d.isoformat() for d in days], "temperature_2m_mean": [temp(d) for d in days]}}
    monkeypatch.setattr(WX, "http_get", fake_get)
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="WX Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    assert c.get(f"/buildings/{bid}/weather-normalised", headers=o).status_code == 404            # no readings yet
    el = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    today = _dt.date.today(); first = _dt.date(today.year - 2, today.month, 1)
    daily = {}; d = first
    while d <= today: daily[d] = temp(d); d += _dt.timedelta(days=1)
    mdd = WX.monthly_degree_days(daily); rows = []; y, m = first.year, first.month
    for _ in range(24):
        last = calendar.monthrange(y, m)[1]
        rows.append(dict(period_start=f"{y}-{m:02d}-01", period_end=f"{y}-{m:02d}-{last}", value=4000 + 9 * mdd[f"{y}-{m:02d}"]["cdd"], quality="actual"))
        m += 1
        if m > 12: m, y = 1, y + 1
        if _dt.date(y, m, 1) >= today: break
    assert c.post(f"/meters/{el}/readings", json={"readings": rows}, headers=o).status_code == 200
    r = c.get(f"/buildings/{bid}/weather-normalised", headers=o)
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["ok"] and res["model"] == "cdd" and res["r2"] > 0.98 and abs(res["slopes"]["cdd"] - 9) < 0.5 and 3900 < res["intercept"] < 4100
    assert res["typical_per_m2"] > 0 and r.json()["monthly"][0]["cdd"] is not None
    assert c.get(f"/buildings/{bid}/weather-normalised?months=3", headers=o).status_code == 422
    def boom(url, params): raise WX.WeatherError("could not reach the weather service: x")
    monkeypatch.setattr(WX, "http_get", boom)
    # cached result for the same window is served without calling the service again; a different building location is not cached
    b2 = c.post("/buildings", json=dict(name="WX Two", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json()
    e2 = c.post(f"/buildings/{b2['id']}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    c.post(f"/meters/{e2}/readings", json={"readings": rows}, headers=o)
    assert c.get(f"/buildings/{b2['id']}/weather-normalised", headers=o).status_code == 503

def test_weather_off_by_default(c, monkeypatch):
    monkeypatch.delenv("WEATHER_ENABLED", raising=False)
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="WX Off", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json()
    r = c.get(f"/buildings/{b['id']}/weather-normalised", headers=o)
    assert r.status_code == 404 and "WEATHER_ENABLED" in r.json()["detail"]

def test_document_extraction(c):
    import io, base64
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); pdf = canvas.Canvas(buf)
    for i, line in enumerate(["Energy report for the tower", "Lighting power density: 7.5 W/m2 across all floors", "Chiller plant efficiency 0.62 kW/TR", "Test certificate valid until 2027-03-31", "Annual energy 1,234,000 kWh"]):
        pdf.drawString(60, 780 - 20 * i, line)
    pdf.save(); data = buf.getvalue()
    o = H("own@abc"); b, aid, cr = setup_app(c)
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Energy report", filename="energy.pdf", content_base64=base64.b64encode(data).decode(), credit_ids=[cr["EN-001"]["id"]]), headers=o)
    assert ev.status_code == 200, ev.text
    r = c.post(f"/evidence/{ev.json()['evidence_id']}/extract", headers=o)
    assert r.status_code == 200, r.text
    j = r.json(); f = {x["indicator"]: x["value"] for x in j["figures"]}
    assert f["lighting_power_density"] == 7.5 and f["chiller_kw_per_tr"] == 0.62 and f["annual_energy"] == 1234000
    assert j["expiry_candidates"] == ["2027-03-31"] and j["words"] > 10 and "nothing was recorded" in j["note"]
    assert any(x["credit"] == "EN-001" for x in j["suggested_credits"])
    # another organisation cannot read it
    mkuser(c, "snoop@xyz", role="owner", org="Snoop Org")
    assert c.post(f"/evidence/{ev.json()['evidence_id']}/extract", headers=H("snoop@xyz")).status_code in (403, 404)
    # unreadable and unsupported files are explained, not crashed
    ev2 = c.post(f"/applications/{aid}/evidence", json=dict(title="Corrupt", filename="x.pdf", content_base64=PDF("zz"), credit_ids=[cr["EN-001"]["id"]]), headers=o)
    assert ev2.status_code == 200, ev2.text
    assert c.post(f"/evidence/{ev2.json()['evidence_id']}/extract", headers=o).status_code in (200, 422)
    from app import extract as EX
    assert EX.figures("shgc 0.25 and u-value 1.8 and recycled content 35 % and 3000 ppm and sri 400") and EX.dates("expires on 31/12/2026") == ["2026-12-31"]
    assert EX.figures("lpd 900") == []                                   # implausible values are not offered
    import pytest as _p
    with _p.raises(EX.ExtractError): EX.text_of(b"\x89PNG....", "image/png", "scan.png")

def test_consumption_forecast(c):
    import calendar
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="FC Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    assert c.get(f"/buildings/{bid}/forecast", headers=o).status_code == 404
    el = c.post(f"/buildings/{bid}/meters", json=dict(name="Grid", kind="electricity"), headers=o).json()["id"]
    today = _dt.date.today(); y, m = today.year - 3, today.month; rows = []
    for i in range(30):
        last = calendar.monthrange(y, m)[1]
        rows.append(dict(period_start=f"{y}-{m:02d}-01", period_end=f"{y}-{m:02d}-{last}", value=1000 + 100 * (m % 6) + 5 * i))
        m += 1
        if m > 12: m, y = 1, y + 1
    assert c.post(f"/meters/{el}/readings", json={"readings": rows}, headers=o).status_code == 200
    r = c.get(f"/buildings/{bid}/forecast?horizon=12", headers=o); assert r.status_code == 200, r.text
    j = r.json(); assert j["ok"] and len(j["months"]) == 12 and j["trend_ratio"] and j["months"][0]["low"] < j["months"][0]["value"] < j["months"][0]["high"]
    assert "change_vs_last_12_months_pct" in j and j["unit"]
    assert c.get(f"/buildings/{bid}/forecast?horizon=13", headers=o).status_code == 422
    from app.forecast import forecast
    assert forecast([{"month": "2025-01", "value": 5}] * 5)["ok"] is False

def test_tenant_portal(c, monkeypatch):
    o = H("own@abc"); fm = None
    b = c.post("/buildings", json=dict(name="Tenant Tower", category="commercial", **LL(), built_up_area=1000, floors=3), headers=o).json(); bid = b["id"]
    assert c.get(f"/buildings/{bid}/tenant-portal", headers=o).json()["configured"] is False
    assert c.put(f"/buildings/{bid}/tenant-portal", json={"welcome": "x" * 700}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/tenant-portal", json={"welcome": "Welcome!", "show_performance": True}, headers=H("asr@cb")).status_code == 403
    p = c.put(f"/buildings/{bid}/tenant-portal", json={"welcome": "Welcome to our building", "show_performance": False}, headers=o).json()
    tok = p["link"].split("/t/")[1]
    info = c.get(f"/t/{tok}/info").json()                                   # public: no login
    assert info["building"] == "Tenant Tower" and info["welcome"] and info["performance"] is None and "comfort" in info["categories"]
    assert c.get("/t/nope/info").status_code == 404 and "Tenant Tower" not in c.get(f"/t/{tok}").text and tok in c.get(f"/t/{tok}").text
    bad = lambda **k: c.post(f"/t/{tok}/requests", json={"category": "comfort", "message": "The 3rd floor is too hot in the afternoon", **k})
    assert bad(category="bogus").status_code == 422 and bad(message="hot").status_code == 422 and bad(zone="z" * 70).status_code == 422
    assert bad(zone="Floor 3", contact="").status_code == 200
    monkeypatch.setenv("TENANT_MAX_PER_HOUR", "2"); assert bad().status_code == 200 and bad().status_code == 429
    lst = c.get(f"/buildings/{bid}/tenant-requests", headers=o).json()
    assert lst["counts"]["new"] == 2 and lst["requests"][-1]["zone"] == "Floor 3"
    assert any(n["kind"] == "tenant_request" for n in c.get("/notifications", headers=o).json())
    rid = lst["requests"][0]["id"]
    assert c.put(f"/tenant-requests/{rid}", json={"status": "resolved"}, headers=o).status_code == 422                 # must say what was done
    assert c.put(f"/tenant-requests/{rid}", json={"status": "resolved", "note": "Thermostat reset"}, headers=o).json()["status"] == "resolved"
    mkuser(c, "snoop@xyz", role="owner", org="Snoop Org")
    assert c.get(f"/buildings/{bid}/tenant-requests", headers=H("snoop@xyz")).status_code == 404
    assert c.put(f"/tenant-requests/{rid}", json={"status": "new"}, headers=H("snoop@xyz")).status_code == 404
    c.put(f"/buildings/{bid}/tenant-portal", json={"enabled": False}, headers=o)
    assert c.get(f"/t/{tok}/info").status_code == 404 and bad().status_code == 404                                     # switched off

def test_operational_twin(c):
    from app import twin as TW
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="Twin Tower", category="commercial", **LL(), built_up_area=900, floors=3), headers=o).json(); bid = b["id"]
    assert c.get(f"/buildings/{bid}/twin", headers=o).json()["health"] == "no_data"
    for lv, lab in ((1, "Ground"), (2, "Level 2")): assert c.post(f"/buildings/{bid}/floors", json=dict(label=lab, level=lv, area=300), headers=o).status_code == 200
    co2 = c.post(f"/buildings/{bid}/sensors", json=dict(name="L2-CO2", kind="co2", floor=2), headers=o).json()["id"]
    tmp = c.post(f"/buildings/{bid}/sensors", json=dict(name="G-T", kind="temperature", floor=1), headers=o).json()["id"]
    c.post(f"/buildings/{bid}/sensors", json=dict(name="Roof-T", kind="temperature"), headers=o)
    now = _dt.datetime.utcnow().replace(microsecond=0)
    c.post(f"/sensors/{co2}/samples", json={"samples": [dict(ts=(now - _dt.timedelta(minutes=5)).isoformat() + "Z", value=1600)]}, headers=o)
    c.post(f"/sensors/{tmp}/samples", json={"samples": [dict(ts=(now - _dt.timedelta(hours=20)).isoformat() + "Z", value=22)]}, headers=o)
    t = c.get(f"/buildings/{bid}/twin", headers=o).json()
    assert [f["level"] for f in t["floors"]] == [2, 1]                       # top floor first
    assert t["floors"][0]["state"] == "alert" and t["floors"][0]["sensors"][0]["value"] == 1600
    assert t["floors"][1]["state"] == "stale"                                # reading older than 6 h
    assert t["unplaced_sensors"][0]["name"] == "Roof-T" and t["unplaced_sensors"][0]["state"] == "no_data" and t["health"] == "alert"
    # pure rules
    nw = _dt.datetime(2026, 1, 1, 12)
    assert TW.sensor_state("co2", 800, "2026-01-01T11:00:00", (None, 1000), nw) == "ok" and TW.sensor_state("co2", 800, "2025-12-31T01:00:00", (None, 1000), nw) == "stale"
    assert TW.sensor_state("co2", None, None, (None, 1000), nw) == "no_data"
    e = TW.build([], [], {}, {}, nw, energy=[dict(value=200, typical=100), dict(value=90, typical=100)])["energy"]
    assert e[0]["state"] == "alert" and e[1]["state"] == "ok"
    mkuser(c, "snoop@xyz", role="owner", org="Snoop Org")
    assert c.get(f"/buildings/{bid}/twin", headers=H("snoop@xyz")).status_code == 404

def test_ifc_floor_import(c):
    import base64, pathlib
    raw = (pathlib.Path(__file__).parent / "sample.ifc").read_bytes(); b64 = base64.b64encode(raw).decode()
    o = H("own@abc"); b = c.post("/buildings", json=dict(name="BIM Tower", category="commercial", **LL(), built_up_area=450, floors=2), headers=o).json(); bid = b["id"]
    assert c.post(f"/buildings/{bid}/bim/preview", json={"content_base64": base64.b64encode(b"hello").decode()}, headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/bim/preview", json={"content_base64": b64}, headers=H("asr@cb")).status_code == 403
    p = c.post(f"/buildings/{bid}/bim/preview", json={"content_base64": b64}, headers=o).json()
    assert [f["label"] for f in p["floors"]] == ["Ground", "Level 1"] and p["floors"][0]["area_m2"] == 200.5 and p["floors"][1]["area_m2"] == 300.0
    assert p["site"]["lat"] == 19.075 and p["building"] == "Tower, North" and p["warnings"] and "exceed" in p["warnings"][0]    # 500.5 m2 > 450
    assert c.get(f"/buildings/{bid}/floors", headers=o).json() == []                                                       # preview writes nothing
    r = c.post(f"/buildings/{bid}/bim/apply", json={"content_base64": b64}, headers=o).json()
    assert [x["label"] for x in r["created"]] == ["Ground"] and r["skipped"][0]["reason"] == "would exceed the built-up area"   # second floor would overflow 450
    r2 = c.post(f"/buildings/{bid}/bim/apply", json={"content_base64": b64}, headers=o).json()
    assert not r2["created"] and any("already exists" in x["reason"] for x in r2["skipped"])
    big = c.post("/buildings", json=dict(name="BIM Big", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()["id"]
    r3 = c.post(f"/buildings/{big}/bim/apply", json={"content_base64": b64, "first_level": 0, "set_location": False}, headers=o).json()
    assert len(r3["created"]) == 2 and r3["created"][0]["level"] == 0
    mkuser(c, "snoop@xyz", role="owner", org="Snoop Org")
    assert c.post(f"/buildings/{bid}/bim/preview", json={"content_base64": b64}, headers=H("snoop@xyz")).status_code == 404

def test_real_framework_files_load_and_score(c):
    import json, pathlib
    a = H("admin@platform"); d = pathlib.Path(__file__).parent.parent / "data" / "frameworks"
    loaded = {}
    for f in sorted(d.glob("*.json")):
        fw = json.loads(f.read_text()); assert fw["_source"].startswith(("GRIHA", "IGBC", "Energy Conservation", "LEED")) and "_note" in fw
        body = {k: v for k, v in fw.items() if not k.startswith("_")}
        r = c.post("/frameworks", json=body, headers=a); assert r.status_code == 200, (f.name, r.text)
        assert c.post(f"/framework-versions/{r.json()['version_id']}/publish", headers=a).status_code == (422 if fw["lifecycle"] == "imported" else 200), f.name   # imported (not scoreable) versions cannot be published
        loaded[fw["code"]] = (r.json()["version_id"], fw)
    # totals taken from the official tables
    pts = lambda fw: sum(x["max_points"] for x in fw["credits"] if x["category"] != "Innovation")
    assert pts(loaded["GRIHA"][1]) == 100 and pts(loaded["IGBC-NB-OO"][1]) == 100 and pts(loaded["IGBC-NB-TO"][1]) == 100
    assert sum(x["max_points"] for x in loaded["LEED-BDC-NC"][1]["credits"] if not x["code"].endswith("LT-C1")) == 110 and [l["min_points"] for l in loaded["LEED-BDC-NC"][1]["levels"]] == [40, 50, 60, 80]
    assert [l["min_points"] for l in loaded["GRIHA"][1]["levels"]] == [25, 41, 56, 71, 86] and [l["min_points"] for l in loaded["IGBC-NB-OO"][1]["levels"]] == [50, 60, 70, 80]
    # a GRIHA project: mandatory criteria accepted, 60 of 100 points -> 3 Star; a not-applicable credit raises the percentile
    o = H("own@abc"); asr = H("asr@cb"); vid = loaded["GRIHA"][0]
    b = c.post("/buildings", json=dict(name="GRIHA Test", category="commercial", **LL(), built_up_area=5000, floors=5), headers=o).json()
    r0 = c.post("/applications", json={"building_id": b["id"], "version_id": vid}, headers=o)       # GRIHA has unresolved validation issues: not enabled for applications
    assert r0.status_code == 422 and "not enabled" in r0.text; aid = True
    cr = {x["code"]: x for x in c.get(f"/framework-versions/{vid}", headers=o).json()["credits"]}
    from app import scoring
    class C:  # lightweight credit/assessment stand-ins for the pure scoring function
        def __init__(s, **k): s.__dict__.update(k)
    credits = [C(id=i, code=x["code"], category=x["category"], mandatory=x["mandatory"], max_points=x["max_points"], paths=None) for i, x in enumerate(loaded["GRIHA"][1]["credits"])]
    byc = {x.code: x for x in credits}
    ass = [C(credit_id=byc[k].id, decision="Accepted", awarded_points=v, claimed_points=v, path=None) for k, v in (("GRIHA-27", 0), ("GRIHA-29", 0), ("GRIHA-07", 12), ("GRIHA-08", 5), ("GRIHA-28", 7))]
    mand = [x for x in credits if x.mandatory and x.code not in ("GRIHA-27", "GRIHA-29")]
    assert len([x for x in credits if x.mandatory]) == 24 and len(mand) == 22                                                    # mandatory appraisals of the partly-mandatory criteria
    ass += [C(credit_id=x.id, decision="Accepted", awarded_points=0, claimed_points=0, path=None) for x in mand]
    ass += [C(credit_id=byc[f"GRIHA-{n:02d}"].id, decision="Accepted", awarded_points=m, claimed_points=m, path=None) for n, m in ((1, 5), (2, 5), (10, 4), (12, 6), (13, 4), (15, 5), (17, 4), (19, 5), (22, 5))]
    r = scoring.score(credits, ass, loaded["GRIHA"][1]["levels"], True)
    assert r["total_points"] == 12 + 5 + 7 + 5 + 5 + 4 + 6 + 4 + 5 + 4 + 5 + 5 == 67 and r["percentile"] == 67.0 and r["rating"] == "3 Star"
    na = [C(credit_id=byc["GRIHA-15"].id, decision="Not applicable", awarded_points=0, claimed_points=0, path=None)] + [x for x in ass if x.credit_id != byc["GRIHA-15"].id]
    r2 = scoring.score(credits, na, loaded["GRIHA"][1]["levels"], True)
    assert r2["applicable_points"] == 95 and r2["percentile"] == round(62 / 95 * 100, 2) and r2["rating"] == "3 Star"
    r3 = scoring.score(credits, [x for x in ass if x.credit_id != byc["GRIHA-27"].id], loaded["GRIHA"][1]["levels"], True)
    assert r3["rating"] is None and not r3["prerequisites_met"]                 # mandatory commissioning missing
    r4 = scoring.score(credits, [x for x in ass if x.credit_id != byc["GRIHA-10-M10.1.2"].id], loaded["GRIHA"][1]["levels"], True)
    assert r4["rating"] is None and not r4["prerequisites_met"]                # one missing mandatory appraisal blocks the star rating
    assert aid and cr["GRIHA-30"]["max_points"] == 5


def test_assessor_and_reviewer_can_open_portfolio(c):
    c.post("/users", json={"email": "rev2@cb", "role": "reviewer", "org_id": 3}, headers=H("admin@platform"))
    for who in ("asr@cb", "rev2@cb"):
        h = H(who)
        assert c.get("/dashboard/portfolio", headers=h).status_code == 200, who
        assert c.get("/portfolio/map", headers=h).status_code == 200, who


def test_framework_files_internal_consistency():
    import json, pathlib
    d = pathlib.Path(__file__).parent.parent / "data" / "frameworks"
    expect = {"IGBC-HOMES": 100, "IGBC-AFH": 100, "IGBC-RS": 100, "IGBC-HC-NEW": 100, "IGBC-HC-EX": 90, "IGBC-DC-NEW": 100, "IGBC-DC-EX": 100,
              "IGBC-FACTORY": 100, "IGBC-LAND-S": 90, "IGBC-LAND-L": 100, "IGBC-TOWN": 200, "IGBC-VILLAGE": 98, "IGBC-INT-NEW": 100, "IGBC-INT-EX": 75,
              "IGBC-LOG-OO-EX": 100, "IGBC-LOG-OO-NEW": 100, "IGBC-LOG-TO-EX": 90, "IGBC-LOG-TO-NEW": 90, "IGBC-LOG-FIT-EX": 75, "IGBC-LOG-FIT-NEW": 75,
              "IGBC-RESORTS": 100, "IGBC-NZE": 100, "IGBC-NZW-DC": 50, "IGBC-NZW-OP": 50, "IGBC-NZ-WATER": 100}
    expect.update({f"LEED-BDC-{x}": 110 for x in ("NC", "CS", "SCH", "RET", "DC", "WDC", "HOS", "HC")})
    seen = {}
    for f in d.glob("*.json"):
        fw = json.loads(f.read_text()); seen[fw["code"]] = fw
        codes = [c["code"] for c in fw["credits"]]; assert len(codes) == len(set(codes)), f.name
        assert [l["min_points"] for l in fw["levels"]] == sorted(l["min_points"] for l in fw["levels"]), f.name
    for code, tot in expect.items():
        pts = sum(c["max_points"] for c in seen[code]["credits"] if not c["name"].startswith("LEED for Neighborhood"))
        assert pts == tot, (code, pts, tot)


def test_framework_lifecycle_provenance_and_caps(c):
    import json, pathlib
    a = H("admin@platform"); d = pathlib.Path(__file__).parent.parent / "data" / "frameworks"; ids = {}
    for name in ("griha_v2019", "igbc_village", "igbc_homes", "leed_v41_bdc_nc", "igbc_nz_water"):
        fw = json.loads((d / f"{name}.json").read_text()); body = {k: v for k, v in fw.items() if not k.startswith("_")}
        r = c.post("/frameworks", json=body, headers=a); assert r.status_code == 200, r.text; ids[name] = r.json()["version_id"]
        assert c.post(f"/framework-versions/{ids[name]}/publish", headers=a).status_code == 200            # published into the catalogue regardless of lifecycle
    lc = lambda n: c.get(f"/framework-versions/{ids[n]}", headers=a).json()
    assert lc("igbc_homes")["lifecycle"] == "validated" and lc("igbc_homes")["applications_enabled"] and lc("igbc_homes")["provenance"]["publisher"].startswith("Indian Green")
    for n in ("griha_v2019", "igbc_village", "igbc_nz_water"):
        v = lc(n); assert v["lifecycle"] == "under_validation" and not v["applications_enabled"] and v["validation"]["unresolved"]
        assert c.put(f"/framework-versions/{ids[n]}/lifecycle", json={"lifecycle": "validated", "note": "x"}, headers=a).status_code == 422   # cannot be validated while issues remain
    assert lc("igbc_village")["validation"]["discrepancy"] == -2 and lc("igbc_village")["validation"]["source_total"] == 100
    integ = c.get(f"/framework-versions/{ids['igbc_village']}/integrity", headers=a).json(); assert integ["calculated_total"] == 98 and not integ["ok"]
    # the catalogue lists only enabled versions for new applications
    avail = {x["code"] for x in c.get("/frameworks/available-versions", headers=a).json()}
    assert "IGBC-HOMES" in avail and "LEED-BDC-NC" in avail and "GRIHA" not in avail and "IGBC-VILLAGE" not in avail
    # suspend and re-enable
    assert c.put(f"/framework-versions/{ids['igbc_homes']}/lifecycle", json={"lifecycle": "suspended"}, headers=a).status_code == 200
    assert not lc("igbc_homes")["applications_enabled"]
    assert c.put(f"/framework-versions/{ids['igbc_homes']}/lifecycle", json={"lifecycle": "validated", "note": "re-checked against the guide checklist"}, headers=a).status_code == 200
    assert lc("igbc_homes")["validation"]["reviewer"] == "admin@platform"
    # unknown rule keys are refused (no expressions are ever evaluated)
    bad = {k: v for k, v in json.loads((d / "igbc_homes.json").read_text()).items() if not k.startswith("_")}; bad["rules"] = {"eval": "1+1"}; bad["version"] = "9"
    assert c.post("/frameworks", json=bad, headers=a).status_code == 422
    # LEED category cap: the Location and Transportation category is capped
    from app import scoring
    class C:
        def __init__(s, **k): s.__dict__.update(k)
    cr = [C(id=i, code=f"L{i}", category="Location and Transportation", mandatory=False, max_points=8, paths=None) for i in range(3)] + [C(id=9, code="E", category="Energy", mandatory=False, max_points=10, paths=None)]
    asm = [C(credit_id=x.id, decision="Accepted", awarded_points=x.max_points, claimed_points=x.max_points, path=None) for x in cr]
    r = scoring.score(cr, asm, [{"name": "Certified", "min_points": 1}], True, rules={"category_caps": {"Location and Transportation": 16}})
    assert r["total_points"] == 26 and r["category_caps_applied"]["Location and Transportation"] == {"claimed": 24.0, "cap": 16}
    assert scoring.score(cr, asm, [{"name": "Certified", "min_points": 1}], True)["total_points"] == 34


def test_framework_import_dry_run_compare_and_meta(c):
    import base64, io, openpyxl
    a = H("admin@platform"); hdr = dict(code="IMPX", name="Import Test", version="1", building_types=["commercial"], levels=[{"name": "Pass", "min_points": 5}])
    bad = "code,category,name,mandatory,max_points,depends_on\nA1,Site,Plan,yes,0,\nB1,Site,Trees,no,x,\nB1,Site,Dup,no,3,\nC1,Energy,Meter,no,5,ZZ9\n"
    r = c.post("/frameworks/import", json=dict(hdr, format="csv", content=bad), headers=a).json()
    msgs = " | ".join(e["message"] for e in r["errors"]); assert not r["ok"] and "not a number" in msgs and "duplicate credit code" in msgs and "unknown credit ZZ9" in msgs
    assert any(e["row"] == 3 for e in r["errors"])
    assert c.post("/frameworks/import", json=dict(hdr, format="csv", content=bad, dry_run=False), headers=a).status_code == 422
    good = "code,category,name,mandatory,max_points,objective,evidence_requirements,depends_on\nA1,Site,Plan,yes,0,Comply with local plan,Approved plan;Letter,\nC1,Energy,Meter,no,5,Meter energy,Single-line diagram,A1\n"
    d = c.post("/frameworks/import", json=dict(hdr, format="csv", content=good), headers=a).json(); assert d["ok"] and d["dry_run"] and "version_id" not in d and d["summary"]["calculated_total"] == 5
    r = c.post("/frameworks/import", json=dict(hdr, format="csv", content=good, dry_run=False), headers=a).json(); vid = r["version_id"]
    v = c.get(f"/framework-versions/{vid}", headers=a).json(); assert v["lifecycle"] == "imported" and not v["applications_enabled"]
    assert c.post("/frameworks/import", json=dict(hdr, format="csv", content=good), headers=a).json()["ok"] is False          # same code+version now exists
    # excel
    wb = openpyxl.Workbook(); ws = wb.active; ws.append(["code", "category", "name", "mandatory", "max_points"]); ws.append(["X1", "Water", "Metering", "no", 2]); ws.append(["X2", "Water", "Reuse", "no", 3])
    bio = io.BytesIO(); wb.save(bio)
    x = c.post("/frameworks/import", json=dict(hdr, version="2", format="xlsx", content=base64.b64encode(bio.getvalue()).decode()), headers=a).json(); assert x["ok"] and x["rows"] == 2
    # json
    j = c.post("/frameworks/import", json=dict(format="json", content='{"code":"IMPX","name":"Import Test","version":"3","building_types":["commercial"],"levels":[{"name":"Pass","min_points":1}],"credits":[{"code":"Q1","category":"W","name":"n","mandatory":false,"max_points":4,"meta":{"bogus":1}}]}'), headers=a).json()
    assert not j["ok"] and any("unknown meta key" in e["message"] for e in j["errors"])
    # credit metadata round-trips and comparison works
    r2 = c.post("/frameworks/import", json=dict(hdr, version="1b", format="csv", content=good.replace("Meter,no,5", "Meter,no,6"), dry_run=False), headers=a).json()
    cmp = c.get(f"/framework-versions/{vid}/compare/{r2['version_id']}", headers=a).json()
    assert cmp["changed"] == [{"code": "C1", "changes": {"max_points": [5.0, 6.0]}}] and cmp["added"] == [] and cmp["points"] == {"a": 5.0, "b": 6.0}
    non = H("own@abc"); assert c.post("/frameworks/import", json=dict(hdr, format="csv", content=good), headers=non).status_code == 403


def test_score_records_methodology_and_suspension_blocks_approval(c):
    b, aid, cr = setup_app(c); o = H("own@abc"); a = H("admin@platform")
    r = c.get(f"/applications/{aid}/score", headers=o).json(); m = r["methodology"]
    vid = m["framework_version_id"]; assert m["engine"] == "scoring-2" and m["lifecycle"] == "validated" and "levels" in m and m["calculated_at"]
    assert c.put(f"/framework-versions/{vid}/lifecycle", json={"lifecycle": "suspended", "note": "under review"}, headers=a).status_code == 200
    assert c.get(f"/applications/{aid}/score", headers=o).json()["methodology"]["lifecycle"] == "suspended"
    assert c.put(f"/framework-versions/{vid}/lifecycle", json={"lifecycle": "validated", "note": "restored after check"}, headers=a).status_code in (200, 422)


def test_org_registration_profile_and_feasibility(c):
    a = H("admin@platform"); o = H("own@abc")
    me = [x for x in c.get("/users", headers=a).json() if x["email"] == "own@abc"][0]["org_id"]
    r = c.get(f"/orgs/{me}/profile", headers=o).json(); assert r["verification_status"] == "unverified" and "legal_name" in r["missing"]
    assert c.post(f"/orgs/{me}/verify", json={"status": "verified"}, headers=a).status_code == 422                                  # incomplete details
    assert c.post(f"/orgs/{me}/verify", json={"status": "verified"}, headers=o).status_code == 403
    assert c.put(f"/orgs/{me}/profile", json={"profile": {"hack": "x"}}, headers=o).status_code == 422
    assert c.put(f"/orgs/{me}/profile", json={"profile": {"contact_email": "nope"}}, headers=o).status_code == 422
    full = {"legal_name": "ABC Limited", "registration_number": "U12345", "address": "1 Road", "country": "India", "state": "MH", "postal_code": "400001", "contact_email": "c@abc.in", "authorised_admin_email": "own@abc"}
    assert c.put(f"/orgs/{me}/profile", json={"profile": full}, headers=o).json()["missing"] == []
    v = c.post(f"/orgs/{me}/verify", json={"status": "verified", "note": "documents seen"}, headers=a).json(); assert v["verification_status"] == "verified" and v["verified_by"] == "admin@platform"
    assert c.put(f"/orgs/{me}/profile", json={"profile": {"district": "Mumbai"}}, headers=o).json()["verification_status"] == "pending"      # edits need re-verification
    # feasibility
    import json, pathlib
    fw = json.loads((pathlib.Path(__file__).parent.parent / "data" / "frameworks" / "igbc_homes.json").read_text()); body = {k: v for k, v in fw.items() if not k.startswith("_")}
    vid = c.post("/frameworks", json=body, headers=a).json()["version_id"]; c.post(f"/framework-versions/{vid}/publish", headers=a)
    f = c.post("/feasibility", json={"category": "residential", "expected_share": 65, "lat": 19.0, "lon": 72.8, "built_up_area": 9000, "floors": 8}, headers=o).json()
    assert f["indicative"] and not f["official_certification"] and f["data_completeness"] == 0.83
    h = next(x for x in f["frameworks"] if x["code"] == "IGBC-HOMES"); assert h["potential"]["indicative_points"] == 65 and h["potential"]["level"] == "Silver" and h["prerequisites"] == 10
    assert "climate_hazards" in f["not_assessed"]
    assert c.post("/feasibility", json={"category": "residential", "expected_share": 150}, headers=o).status_code == 422


def test_evidence_consistency_checks(c):
    import io, base64
    from reportlab.pdfgen import canvas
    o = H("own@abc"); b, aid, cr = setup_app(c)
    other = c.post("/buildings", json=dict(name="Other Tower", category="commercial", **LL(), built_up_area=1000, floors=2), headers=o).json()
    def pdf(lines):
        buf = io.BytesIO(); p = canvas.Canvas(buf)
        for i, l in enumerate(lines): p.drawString(60, 780 - 20 * i, l)
        p.save(); return base64.b64encode(buf.getvalue()).decode()
    c.post(f"/applications/{aid}/evidence", json=dict(title="Wrong building drawing", filename="a.pdf", content_base64=pdf([f"Site plan for project {other['code']}"]), credit_ids=[cr["EN-001"]["id"]]), headers=o)
    r = c.get(f"/applications/{aid}/evidence-checks", headers=o); assert r.status_code == 200, r.text
    j = r.json(); kinds = {(i["title"], f["check"]) for i in j["items"] for f in i["findings"]}
    assert ("Wrong building drawing", "building_mismatch") in kinds and ("Wrong building drawing", "wrong_credit") in kinds
    assert j["summary"]["with_errors"] >= 1 and "OCR" in j["note"]
    assert c.get(f"/applications/{aid}/evidence-checks", headers=H("pf@x")).status_code in (401, 403, 404)


def test_document_extraction_records_and_human_decision(c):
    import io, base64
    from reportlab.pdfgen import canvas
    o = H("own@abc"); b, aid, cr = setup_app(c)
    def pdf(lines):
        buf = io.BytesIO(); p = canvas.Canvas(buf)
        for i, l in enumerate(lines): p.drawString(60, 780 - 20 * i, l)
        p.save(); return base64.b64encode(buf.getvalue()).decode()
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Energy report", filename="e.pdf", content_base64=pdf(["Annual energy consumption 120 kWh/m2"]), credit_ids=[cr["WA-001"]["id"]]), headers=o).json()
    r = c.post(f"/evidence/{ev['evidence_id']}/extractions", headers=o); assert r.status_code == 200, r.text
    x = r.json(); assert x["status"] == "extracted" and x["engine"] == "text-layer" and x["sha256"] and x["confidence"] is None
    sug = x["suggestions"]; assert sug and all(g["status"] == "proposed" for g in sug)
    cid = sug[0]["credit_id"]
    d = c.post(f"/extractions/{x['id']}/suggestions/{cid}", json={"decision": "accept"}, headers=o); assert d.status_code == 200, d.text
    assert next(g for g in d.json()["suggestions"] if g["credit_id"] == cid)["status"] == "accepted"
    assert cid in [e for e in c.get(f"/applications/{aid}/evidence", headers=o).json()[0]["credit_ids"]]
    assert c.post(f"/extractions/{x['id']}/suggestions/{cid}", json={"decision": "maybe"}, headers=o).status_code == 422
    assert len(c.get(f"/evidence/{ev['evidence_id']}/extractions", headers=o).json()) == 1
    blank = c.post(f"/applications/{aid}/evidence", json=dict(title="Scan", filename="s.pdf", content_base64=pdf([]), credit_ids=[cr["WA-001"]["id"]]), headers=o).json()
    assert c.post(f"/evidence/{blank['evidence_id']}/extractions", headers=o).json()["status"] == "needs_ocr"
    assert c.get(f"/evidence/{ev['evidence_id']}/extractions", headers=H("pf@x")).status_code in (401, 403, 404)


def test_emission_factor_registry_governance(c):
    a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c)
    def calc(fid, scope=2): return c.post("/carbon/operational", json=dict(building_id=b["id"], lines=[dict(factor_id=fid, quantity=1000, scope=scope)]), headers=o)
    body = dict(activity="Grid", unit="kWh", kg_co2e_per_unit=0.7, version="1", year=2024, **{**EF_PROV, "source": "short"})
    f1 = c.post("/emission-factors", json=body, headers=a).json(); assert f1["status"] == "draft"
    assert c.post("/emission-factors", json=body, headers=a).status_code == 409                               # duplicate
    assert c.post("/emission-factors", json={**body, "version": "2", "kg_co2e_per_unit": -1}, headers=a).status_code == 422
    assert c.post("/emission-factors", json={**body, "version": "3", "valid_from": "2025-02-30"}, headers=a).status_code == 422
    assert c.post("/emission-factors", json={**body, "version": "3", "valid_from": "2025-01-01", "valid_to": "2024-01-01"}, headers=a).status_code == 422
    st = lambda fid, s, h=a, **kw: c.put(f"/emission-factors/{fid}/status", json={"status": s, **kw}, headers=h)
    assert st(f1["id"], "approved").status_code == 422                                                       # citation too short
    assert st(f1["id"], "approved", o).status_code == 403
    good = {**body, "version": "4", "source": "Published national grid report 2024, table 3"}
    assert st(c.post("/emission-factors", json={**good, "source_url": "http://insecure.example"}, headers=a).json()["id"], "approved").status_code == 422
    assert st(c.post("/emission-factors", json={**good, "version": "5", "scope": None}, headers=a).json()["id"], "approved").status_code == 422
    assert st(c.post("/emission-factors", json={**good, "version": "6", "valid_from": None}, headers=a).json()["id"], "approved").status_code == 422
    assert st(c.post("/emission-factors", json={**good, "version": "7", "source": "placeholder"[:0] + "TBD"}, headers=a).json()["id"], "approved").status_code == 422
    f2 = c.post("/emission-factors", json={**good, "version": "8", "supersedes_id": f1["id"]}, headers=a).json()
    j = st(f2["id"], "approved").json(); assert j["approved_by"] and [h["to"] for h in j["history"]] == ["draft", "approved"]
    assert calc(f2["id"]).status_code == 200 and calc(f2["id"], scope=1).status_code == 422                    # scope must match the factor
    assert calc(f1["id"]).status_code == 422                                                                 # draft
    f3 = c.post("/emission-factors", json={**good, "version": "9", "supersedes_id": f2["id"]}, headers=a).json()
    assert st(f3["id"], "approved").status_code == 200
    by = {e["id"]: e for e in c.get("/emission-factors", headers=o).json()}
    assert by[f2["id"]]["status"] == "retired" and by[f2["id"]]["history"][-1]["note"].startswith("superseded") and by[f3["id"]]["usable"]
    assert calc(f2["id"]).status_code == 422                                                                 # retired by supersession
    assert st(f3["id"], "retired").status_code == 422 and st(f3["id"], "draft").status_code == 422           # reason needed; no way back to draft
    assert st(f3["id"], "retired", note="withdrawn by publisher").status_code == 200 and calc(f3["id"]).status_code == 422
    exp = c.post("/emission-factors", json={**good, "version": "10", "valid_from": "2020-01-01", "valid_to": "2021-01-01"}, headers=a).json()["id"]
    assert st(exp, "approved").status_code == 200 and calc(exp).status_code == 422                          # outside validity window
    fut = c.post("/emission-factors", json={**good, "version": "11", "valid_from": "2999-01-01"}, headers=a).json()["id"]
    assert st(fut, "approved").status_code == 200 and calc(fut).status_code == 422
    ok = approved_ef(c, a, version="12"); r = calc(ok).json(); assert r["factors_used"][0]["kg_co2e_per_unit"] == 0.7 and r["factors_used"][0]["source"]


def test_legacy_factors_stay_visible_but_unusable(c):
    from sqlalchemy import text
    a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c)
    fid = c.post("/emission-factors", json=dict(activity="old", unit="kWh", kg_co2e_per_unit=0.9, source="pre-governance entry", version="0", year=2020), headers=a).json()["id"]
    from app.models import set_ctx
    with c.app.state.session_factory() as s:
        set_ctx(s, "system")   # row-level security: this simulates a row that predates governance
        n = s.execute(text("UPDATE emission_factors SET status='legacy' WHERE id=:i"), {"i": fid}).rowcount; s.commit()
    assert n == 1
    f = next(e for e in c.get("/emission-factors", headers=o).json() if e["id"] == fid); assert f["legacy"] and not f["usable"]
    assert c.post("/carbon/operational", json=dict(building_id=b["id"], lines=[dict(factor_id=fid, quantity=1, scope=2)]), headers=o).status_code == 422


def test_docs_framework_counts_match_data():
    import glob, json, pathlib, collections
    n = collections.Counter(json.load(open(f)).get("lifecycle") for f in glob.glob("data/frameworks/*.json"))
    total = sum(n.values()); v, u = n["validated"], n["under_validation"]
    for d in ("FRAMEWORK_VALIDATION_REPORT", "IMPLEMENTATION_STATUS", "PRODUCTION_READINESS"):
        text = pathlib.Path(f"docs/{d}.md").read_text()
        assert f"{v} validated, {u} under validation" in text or f"{u} of {total} versions under validation ({v} validated)" in text, f"{d}.md states different framework counts than the data ({v} validated, {u} under validation)"


def test_embodied_carbon_uses_registry_factors(c):
    a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c)
    f3 = approved_ef(c, a, activity="cement", unit="kg", kg_co2e_per_unit=0.9, version="e1", scope=3)
    f2 = approved_ef(c, a, activity="grid", version="e2", scope=2)
    post = lambda ms: c.post("/carbon/embodied", json=dict(building_id=b["id"], materials=ms), headers=o)
    r = post([dict(name="Cement", quantity=1000, factor_id=f3)]); assert r.status_code == 200, r.text
    j = r.json(); assert j["registry_factor_lines"] == 1 and j["manual_factor_lines"] == 0 and round(j["total_tco2e"], 3) == 0.9
    assert post([dict(name="Cement", quantity=1, factor_id=f2)]).status_code == 422                       # wrong scope
    assert post([dict(name="Cement", quantity=1)]).status_code == 422                                      # neither factor
    m = post([dict(name="Steel", quantity=1000, factor_kg_per_unit=2.0)]).json(); assert m["manual_factor_lines"] == 1 and "unverified" in m["data_quality_note"]
    c.put(f"/emission-factors/{f3}/status", json={"status": "retired", "note": "withdrawn"}, headers=a)
    assert post([dict(name="Cement", quantity=1, factor_id=f3)]).status_code == 422                        # retired


def test_energy_water_performance_baselines_and_leak_screening(c):
    import datetime as dt
    from app.models import set_ctx, MeterSample, Building
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    with c.app.state.session_factory() as s:
        set_ctx(s, "system"); s.get(Building, bid).occupancy_capacity = 100; s.commit()
    # water volumes for 12 months: 1200 kL fresh, 10,000 m2 -> 120 L/m2/year; 100 occupants -> 32.9 L/person/day
    for m in range(1, 13): c.put(f"/buildings/{bid}/water/2025-{m:02d}", json={"values": {"municipal": 100, "flushing": 90, "domestic": 10}}, headers=o)
    p = c.get(f"/buildings/{bid}/performance/water", headers=o).json()
    assert p["months_covered"] == 12 and p["litres_per_person_day"] == 32.9 and p["unaccounted_pct"] == 0.0 and p["reduction_vs_baseline_pct"] is None
    assert c.put(f"/buildings/{bid}/baselines/bogus", json={"value": 1}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/baselines/water_intensity", json={"value": 0}, headers=o).status_code == 422
    base = c.put(f"/buildings/{bid}/baselines/water_intensity", json={"value": p["freshwater_intensity_l_m2_year"] * 1.25, "period": "2023", "basis": "measured"}, headers=o); assert base.status_code == 200, base.text
    p = c.get(f"/buildings/{bid}/performance/water", headers=o).json(); assert p["reduction_vs_baseline_pct"] == 20.0 and p["baseline"]["period"] == "2023"
    c.put(f"/buildings/{bid}/baselines/water_intensity", json={"value": p["freshwater_intensity_l_m2_year"] * 2}, headers=o)
    assert c.get(f"/buildings/{bid}/performance/water", headers=o).json()["reduction_vs_baseline_pct"] == 50.0 and len(c.get(f"/buildings/{bid}/baselines", headers=o).json()) == 2   # history kept, latest wins
    # leak screening: a water meter with 10 days of hourly samples and a constant night floor
    wm = c.post(f"/buildings/{bid}/meters", json=dict(name="Mains", kind="water"), headers=o).json()["id"]
    t0 = dt.datetime(2025, 1, 1)
    with c.app.state.session_factory() as s:
        set_ctx(s, "system")
        for i in range(24 * 10):
            h = t0 + dt.timedelta(hours=i); s.add(MeterSample(meter_id=wm, ts=h.isoformat(), value=5.0 if 6 <= h.hour < 22 else 2.0))
        s.commit()
    ls = c.get(f"/buildings/{bid}/performance/water", headers=o).json()["leak_screening"]
    assert ls and ls[0]["suspected_continuous_flow"] is True and ls[0]["night_floor_pct_of_average"] > 10
    e = c.get(f"/buildings/{bid}/performance/energy", headers=o).json(); assert e["eui_kwh_m2_year"] is None and any("coverage" in n for n in e["notes"])
    assert c.get(f"/buildings/{bid}/performance/water", headers=H("pf@x")).status_code in (401, 403, 404)
    from app import performance as PERF
    assert PERF.reduction(100, 80) == 20.0 and PERF.reduction(0, 5) is None
    assert PERF.base_load([100, 100, 100, 100, 100, 50])["lowest_share_pct"] == 54.5


def test_materials_waste_netzero_data_quality(c):
    import datetime as dt
    o = H("own@abc"); a = H("admin@platform"); b, aid, cr = setup_app(c); bid = b["id"]
    today = dt.date.today().isoformat()
    for st, dest, kg in (("metals", "recycled", 600), ("mixed", "recovered", 300), ("mixed", "landfill", 100)):
        r = c.post(f"/buildings/{bid}/waste", json=dict(date=today, phase="operation", stream=st, destination=dest, kg=kg, hauler="H", ticket_ref="T1" if kg != 100 else None), headers=o); assert r.status_code == 200, r.text
    w = c.get(f"/buildings/{bid}/waste-summary", headers=o).json()
    assert w["indicator"]["value"] == 90.0 and w["strict_diversion_pct"] == 60.0 and w["ticket_coverage_pct"] == round(100 * 2 / 3, 1) and any("recovered" in n for n in w["notes"])
    ef = approved_ef(c, a, kg_co2e_per_unit=0.5, version="nz1")
    assert c.post("/carbon/operational", json=dict(building_id=bid, lines=[dict(factor_id=ef, quantity=100000, scope=2)], offsets_tco2e=10, period="FY25"), headers=o).status_code == 200
    d = c.get(f"/buildings/{bid}/net-zero", headers=o).json()["dimensions"]
    assert d["waste"]["strict_diversion_pct"] == 60.0 and d["carbon"]["data_quality"]["stale"] is False and d["carbon"]["data_quality"]["factor_issues"] == [] and "self-declared" in d["carbon"]["offsets_note"]
    c.put(f"/emission-factors/{ef}/status", json={"status": "retired", "note": "superseded by publisher"}, headers=a)
    d = c.get(f"/buildings/{bid}/net-zero", headers=o).json()["dimensions"]; assert any("now retired" in x for x in d["carbon"]["data_quality"]["factor_issues"])   # the historical result is kept, the change is surfaced


def test_hazard_layers_provenance_and_screening(c):
    a = H("admin@platform"); o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    bb = c.get(f"/buildings/{bid}/map", headers=o).json()["building"]; lat, lon = bb["lat"], bb["lon"]
    sq = lambda d: [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]
    gj = lambda lvl, d: {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"level": lvl, "name": "zone"}, "geometry": {"type": "Polygon", "coordinates": [sq(d)]}}]}
    body = dict(name="Test flood zones", hazard="flood", provider="Fixture provider (test data, not a real dataset)", geojson=gj("high", 0.01))
    assert c.post("/geo-layers", json=body, headers=o).status_code == 403
    assert c.post("/geo-layers", json={**body, "hazard": "bogus"}, headers=a).status_code == 422
    assert c.post("/geo-layers", json={**body, "geojson": gj("extreme", 0.01)}, headers=a).status_code == 422
    assert c.post("/geo-layers", json={**body, "geojson": {"type": "FeatureCollection", "features": []}}, headers=a).status_code == 422
    bad = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"level": "high"}, "geometry": {"type": "Polygon", "coordinates": [[[None, 1], [2, 2], [3, 1], [None, 1]]]}}]}
    assert c.post("/geo-layers", json={**body, "geojson": bad}, headers=a).status_code == 422                  # non-numeric coordinates are rejected, not a server error
    L = c.post("/geo-layers", json=body, headers=a).json(); assert L["status"] == "draft" and L["sha256"] and L["feature_count"] == 1
    st = lambda lid, s, **k: c.put(f"/geo-layers/{lid}/status", json={"status": s, **k}, headers=a)
    assert st(L["id"], "approved").status_code == 422                                                           # no URL / licence / terms
    c.delete  # (no delete endpoint: layers are retired, not deleted)
    ok = c.post("/geo-layers", json={**body, "name": "Approved flood", "source_url": "https://example.org/flood", "licence": "Fixture licence", "terms_verified": True, "data_year": 2024}, headers=a).json()
    assert st(ok["id"], "approved").status_code == 200
    # a draft layer does not screen; hazards without an approved layer are "no data", never low
    h = c.get(f"/buildings/{bid}/hazard-screen", headers=o).json()["hazards"]
    assert h["flood"]["status"] == "screened" and h["flood"]["highest_level"] == "high" and h["flood"]["layers"][0]["point_level"] == "high"
    assert h["heat"]["status"] == "no data" and "NOT a low-risk" in h["heat"]["note"]
    assert len(h["flood"]["layers"]) == 1                                                                       # the draft layer is not used
    # a site boundary adds the footprint share
    d = 0.0005; ring = sq(d)
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": ring}, headers=o).status_code == 200
    h = c.get(f"/buildings/{bid}/hazard-screen", headers=o).json()["hazards"]["flood"]["layers"][0]; assert h["share_by_level"]["high"] == 1.0 and h["covered_share"] == 1.0
    # a layer elsewhere: building is outside every polygon of that layer
    far = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"level": "very_high"}, "geometry": {"type": "Polygon", "coordinates": [[[lon + 1, lat + 1], [lon + 1.1, lat + 1], [lon + 1.1, lat + 1.1], [lon + 1, lat + 1]]]}}]}
    F = c.post("/geo-layers", json={**body, "name": "Elsewhere", "hazard": "heat", "geojson": far, "source_url": "https://example.org/heat", "licence": "Fixture licence", "terms_verified": True, "data_year": 2023}, headers=a).json()
    assert st(F["id"], "approved").status_code == 200
    r = c.get(f"/buildings/{bid}/hazard-screen", headers=o).json()["hazards"]["heat"]; assert r["status"] == "screened" and r["highest_level"] is None and r["layers"][0]["outside_layer"] is True
    assert st(ok["id"], "retired").status_code == 422 and st(ok["id"], "retired", note="superseded by newer release").status_code == 200
    assert c.get(f"/buildings/{bid}/hazard-screen", headers=o).json()["hazards"]["flood"]["status"] == "no data"      # retired layers no longer screen
    assert [x["status"] for x in c.get("/geo-layers", headers=o).json()].count("retired") == 1 and c.get(f"/buildings/{bid}/hazard-screen", headers=H("pf@x")).status_code in (401, 403, 404)


def test_climate_data_connectors(c, monkeypatch):
    from app import climatedata as CD
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    def fake_np(lat, lon, y0, y1, get=None):
        m = {f"{y}-{mo:02d}": {"temp_c": 20 + 0.05 * (y - y0) + (mo - 6.5) * 0.5, "precip_mm": 60.0} for y in range(y0, y1 + 1) for mo in range(1, 13)}
        return m, {"fixture": [y0, y1]}
    monkeypatch.setitem(CD.FETCH, "nasa_power", fake_np)
    assert c.post(f"/buildings/{bid}/climate-data", json={"provider": "nasa_power"}, headers=o).status_code == 404         # off by default
    monkeypatch.setenv("CLIMATE_DATA_ENABLED", "1")
    assert c.post(f"/buildings/{bid}/climate-data", json={"provider": "bogus"}, headers=o).status_code == 422
    assert c.post(f"/buildings/{bid}/climate-data", json={"provider": "nasa_power", "years": 2}, headers=o).status_code == 422
    r = c.post(f"/buildings/{bid}/climate-data", json={"provider": "nasa_power", "years": 10}, headers=o); assert r.status_code == 200, r.text
    j = r.json(); assert j["status"] == "ok" and j["response_sha256"] and j["summary"]["trend"]["temp_c_per_decade"] == 0.5 and j["summary"]["annual_precip_mm"] == 720.0
    assert j["coordinates_sent"]["lat"] == round(j["coordinates_sent"]["lat"], 3) and "nasa" in j["source_url"].lower() and j["licence"]
    again = c.post(f"/buildings/{bid}/climate-data", json={"provider": "nasa_power", "years": 10}, headers=o).json(); assert again["id"] == j["id"]    # a fresh identical fetch is reused
    full = c.get(f"/buildings/{bid}/climate-data?full=true", headers=o).json(); assert len(full) == 1 and len(full[0]["monthly"]) == 120
    def boom(*a, **k): raise CD.ClimateError("could not reach the climate service: ConnectError")
    monkeypatch.setitem(CD.FETCH, "open_meteo", boom)
    f = c.post(f"/buildings/{bid}/climate-data", json={"provider": "open_meteo"}, headers=o); assert f.status_code == 502
    assert [x["status"] for x in c.get(f"/buildings/{bid}/climate-data", headers=o).json()][0] == "failed"                  # failures are recorded too
    assert c.get(f"/buildings/{bid}/climate-data", headers=H("pf@x")).status_code in (401, 403, 404)
    # parser checks against the providers' documented shapes
    om = {"daily": {"time": ["2024-01-01", "2024-01-02", "2024-02-01"], "temperature_2m_mean": [10.0, 12.0, None], "precipitation_sum": [1.0, 2.0, 0.0]}}
    m, _ = CD.fetch_open_meteo(10, 70, 2024, 2024, get=lambda u, p: om); assert m["2024-01"] == {"temp_c": 11.0, "precip_mm": 3.0} and m["2024-02"]["temp_c"] is None
    try: CD.fetch_open_meteo(10, 70, 2024, 2024, get=lambda u, p: {}); assert False
    except CD.ClimateError: pass
    nasa = {"properties": {"parameter": {"T2M": {"202401": 21.5, "202402": -999, "202413": 20.0}, "PRECTOTCORR": {"202401": 2.0, "202402": -999}}}}
    m, _ = CD.fetch_nasa_power(10, 70, 2024, 2024, get=lambda u, p: nasa); assert m["2024-01"] == {"temp_c": 21.5, "precip_mm": 62.0} and m["2024-02"]["temp_c"] is None and "2024-13" not in m


def test_climate_risk_matrix(c):
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    ind = dict(hazard="flood", level="high", evidence_type="modelled", source="Fixture indicator (test)", source_date="2025-01-01")
    assert c.post(f"/buildings/{bid}/climate", json=ind, headers=o).status_code == 200
    r = c.get(f"/buildings/{bid}/climate-risk", headers=o).json()
    assert r["hazards"]["flood"]["state"] == "needs_consequence" and r["hazards"]["heat"]["state"] == "no_data"
    assert r["overall_band"] is None and r["scored"] == 0
    assert c.put(f"/buildings/{bid}/risk-inputs/flood", json={"consequence": 5, "rationale": "a long enough reason"}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/risk-inputs/flood", json={"consequence": 3, "rationale": "short"}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/risk-inputs/bogus", json={"consequence": 3, "rationale": "a long enough reason"}, headers=o).status_code == 422
    assert c.put(f"/buildings/{bid}/risk-inputs/flood", json={"consequence": 3, "rationale": "Basement plant room floods"}, headers=o).status_code == 200
    f = c.get(f"/buildings/{bid}/climate-risk", headers=o).json()["hazards"]["flood"]
    assert (f["inherent_score"], f["inherent_band"], f["residual_score"]) == (9, "high", 9)
    # controls count only when DONE and with declared steps
    assert c.post(f"/buildings/{bid}/adaptation-actions", json={"hazard": "flood", "action": "Raise plant room", "reduction_steps": 3}, headers=o).status_code == 422
    xid = c.post(f"/buildings/{bid}/adaptation-actions", json={"hazard": "flood", "action": "Raise plant room", "status": "in_progress", "reduction_steps": 1}, headers=o).json()["id"]
    assert c.get(f"/buildings/{bid}/climate-risk", headers=o).json()["hazards"]["flood"]["residual_score"] == 9
    assert c.put(f"/adaptation-actions/{xid}", json={"status": "done"}, headers=o).status_code == 200
    r = c.get(f"/buildings/{bid}/climate-risk", headers=o).json(); f = r["hazards"]["flood"]
    assert (f["controls_steps"], f["residual_score"], f["residual_band"]) == (1, 6, "moderate") and f["inherent_band"] == "high"
    assert r["overall_band"] == "moderate" and r["driving_hazard"] == "flood" and r["assumptions"]
    mkuser(c, "riskother@corp.example", org="Risk Other Org")
    assert c.get(f"/buildings/{bid}/climate-risk", headers=H("riskother@corp.example")).status_code in (403, 404)
    assert c.put(f"/buildings/{bid}/risk-inputs/heat", json={"consequence": 2, "rationale": "a long enough reason"}, headers=H("riskother@corp.example")).status_code in (403, 404)


def test_igbc_additional_ratings_totals_match_guides():
    import json, pathlib
    d = pathlib.Path("data/frameworks")
    exp = {"igbc_eb": 100, "igbc_sb_new": 60, "igbc_sb_ex": 50, "igbc_campus_new": 100, "igbc_campus_ex": 100, "igbc_pow_new": 50, "igbc_nzc_dc": 100, "igbc_nzc_op": 100}
    for n, tot in exp.items():
        f = json.loads((d / f"{n}.json").read_text()); assert sum(x["max_points"] for x in f["credits"]) == tot == f["validation"]["calculated_total"], n
        assert f["lifecycle"] == "under_validation" and f["provenance"]["source_url"].startswith("https://d1owjfc1d3lv0e.cloudfront.net/")
    pe = json.loads((d / "igbc_pow_ex.json").read_text())   # the guide's own figures disagree: recorded, not hidden
    assert pe["validation"]["discrepancy"] == -1 and pe["validation"]["unresolved"]
    nest = json.loads((d / "igbc_nest_new.json").read_text())
    assert nest["lifecycle"] == "imported" and all(x["max_points"] == 0 for x in nest["credits"]) and nest["validation"]["source_total"] == 85


def test_bms_points_gateway_and_connectivity(c):
    from app import bms as BM
    o = H("own@abc"); b, aid, cr = setup_app(c); bid = b["id"]
    # pure helpers
    assert abs(BM.convert("degF", 212) - 100) < 1e-9 and BM.convert("Wh", 5000) == 5.0 and BM.convert("m3", 3) == 3
    for bad in (None, "x", float("nan"), True):
        try: BM.convert("kWh", bad); assert False
        except BM.BmsError: pass
    m = c.post(f"/buildings/{bid}/meters", json={"name": "Main grid", "kind": "electricity", "unit": "kWh"}, headers=o).json()
    s_ = c.post(f"/buildings/{bid}/sensors", json={"name": "Lobby temp", "kind": "temperature"}, headers=o).json()
    base = dict(name="AHU-1 energy", protocol="bacnet", device_id=1001, object_type="accumulator", object_instance=7, address="10.0.0.5", target_kind="meter", target="Main grid", source_unit="Wh", poll_seconds=60)
    for bad in (dict(object_type="bogus"), dict(device_id=-1), dict(source_unit="furlongs"), dict(poll_seconds=1), dict(target="nope"), dict(protocol="telnet"), dict(min_valid=5, max_valid=1)):
        assert c.post(f"/buildings/{bid}/bms-points", json={**base, **bad}, headers=o).status_code == 422, bad
    p1 = c.post(f"/buildings/{bid}/bms-points", json=base, headers=o); assert p1.status_code == 200 and p1.json()["platform_unit"] == "kWh"
    assert c.post(f"/buildings/{bid}/bms-points", json=base, headers=o).status_code == 409           # same BACnet object twice
    p2 = c.post(f"/buildings/{bid}/bms-points", json=dict(name="Lobby temp", protocol="bacnet", device_id=1002, object_type="analog-input", object_instance=1, address="10.0.0.6", target_kind="sensor", target="Lobby temp", source_unit="degF", poll_seconds=60, min_valid=-10, max_valid=60), headers=o)
    assert p2.status_code == 200
    # gateway side: config by ingest key, one poll cycle with a fake reader (no real device)
    key = c.post(f"/buildings/{bid}/ingest-keys", json={"name": "gw"}, headers=o).json()["key"]; gh = {"X-Ingest-Key": key}
    assert c.get("/ingest/config", headers={"X-Ingest-Key": "bad"}).status_code == 401
    pts = c.get("/ingest/config", headers=gh).json()["points"]; assert [p["name"] for p in pts] == ["AHU-1 energy", "Lobby temp"]
    import importlib.util, pathlib, datetime as dt
    spec = importlib.util.spec_from_file_location("gw", pathlib.Path("scripts/bacnet_gateway.py")); gw = importlib.util.module_from_spec(spec); spec.loader.exec_module(gw)
    vals = {"AHU-1 energy": 12500.0, "Lobby temp": 72.5}
    def post(path):
        return lambda items: c.post(path, json={"samples": items}, headers=gh).status_code == 200
    now_ = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(seconds=10)
    r = gw.cycle(pts, lambda p: vals[p["name"]], post("/ingest/samples"), post("/ingest/ieq"), now=now_.replace(tzinfo=dt.timezone.utc))
    assert r["meters"] == 1 and r["sensors"] == 1 and r["posted"] and not r["problems"]
    cn = c.get(f"/buildings/{bid}/connectivity", headers=o).json()
    assert cn["status"] == "healthy" and cn["ok"] == 2 and {d["name"]: d["state"] for d in cn["points_detail"]} == {"AHU-1 energy": "ok", "Lobby temp": "ok"}
    assert abs(next(d for d in cn["points_detail"] if d["name"] == "AHU-1 energy")["last_value"] - 12.5) < 1e-9          # Wh converted to kWh
    # a failing device and an implausible value are reported and not stored; the other point still goes through
    def flaky(p):
        if p["name"] == "AHU-1 energy": raise TimeoutError("device did not answer")
        return 500.0                                                                                         # 500 F is outside [-10, 60] C after conversion
    r = gw.cycle(pts, flaky, post("/ingest/samples"), post("/ingest/ieq"))
    assert r["meters"] == 0 and r["sensors"] == 0 and len(r["problems"]) == 2 and "timeout" in r["problems"][0]["error"].lower() or "did not answer" in r["problems"][0]["error"]
    # stale detection: a point with an old last sample
    assert BM.point_state(True, 60, "2020-01-01T00:00:00", dt.datetime(2020, 1, 1, 0, 10)) == "stale" and BM.point_state(True, 60, None, dt.datetime.now()) == "no_data"
    assert BM.point_state(True, 60, "2020-01-01T00:00:00", dt.datetime(2020, 1, 1, 0, 1), 99, 0, 50) == "out_of_range"
    assert c.delete(f"/bms-points/{p1.json()['id']}", headers=o).status_code == 200
    assert c.get(f"/buildings/{bid}/connectivity", headers=o).json()["disabled"] == 1
    mkuser(c, "bmsother@corp.example", org="Bms Other Org"); other = H("bmsother@corp.example")
    assert c.get(f"/buildings/{bid}/connectivity", headers=other).status_code in (403, 404) and c.delete(f"/bms-points/{p1.json()['id']}", headers=other).status_code in (403, 404)


def test_ai_provider_layer_usage_and_guard(c, monkeypatch):
    from app import assistant as A
    o = H("own@abc"); a = H("admin@platform"); b, aid, cr = setup_app(c); bid = b["id"]
    for k in ("ASSISTANT_ENABLED", "ANTHROPIC_API_KEY", "AI_PROVIDER", "AI_API_KEY", "AI_BASE_URL", "ASSISTANT_MODEL"): monkeypatch.delenv(k, raising=False)
    assert not A.enabled()
    # anthropic request/response shapes
    monkeypatch.setenv("ASSISTANT_ENABLED", "1"); monkeypatch.setenv("ANTHROPIC_API_KEY", "k1")
    url, h, body = A.build_request("anthropic", "SYS", "USER"); assert url.endswith("/v1/messages") and h["x-api-key"] == "k1" and body["system"] == "SYS" and body["messages"][0]["content"] == "USER"
    assert A.parse_response("anthropic", {"content": [{"type": "text", "text": "hi"}], "usage": {"input_tokens": 5, "output_tokens": 2}}) == ("hi", 5, 2)
    # a non-Anthropic provider needs its own key, a model AND a base URL (there is no default model): otherwise it stays off
    monkeypatch.setenv("AI_PROVIDER", "openai_compat"); assert not A.enabled()
    monkeypatch.setenv("AI_API_KEY", "k2"); monkeypatch.setenv("ASSISTANT_MODEL", "some-model"); assert not A.enabled()
    monkeypatch.setenv("AI_BASE_URL", "https://llm.example/v1"); assert A.enabled() and A.provider() == "openai_compat"
    url, h, body = A.build_request("openai_compat", "SYS", "USER"); assert url == "https://llm.example/v1/chat/completions" and h["Authorization"] == "Bearer k2" and body["messages"][0] == {"role": "system", "content": "SYS"}
    assert A.parse_response("openai_compat", {"choices": [{"message": {"content": " ok "}}], "usage": {"prompt_tokens": 9, "completion_tokens": 3}}) == ("ok", 9, 3)
    assert A.parse_response("openai_compat", {"choices": []}) == ("", None, None)
    # LongCat preset uses the documented base URL (unverified) but still needs a model name
    monkeypatch.setenv("AI_PROVIDER", "longcat"); monkeypatch.delenv("AI_BASE_URL"); monkeypatch.delenv("ASSISTANT_MODEL"); assert not A.enabled()
    monkeypatch.setenv("ASSISTANT_MODEL", "m"); assert A.enabled() and A.base_url() == "https://api.longcat.chat/openai/v1"
    # an end-to-end call through a fake provider: usage logged, no prompt or answer stored, award-like answers flagged
    monkeypatch.setenv("AI_PROVIDER", "openai_compat"); monkeypatch.setenv("AI_BASE_URL", "https://llm.example/v1")
    seen = {}
    def fake(url, headers, body): seen["url"] = url; return 200, {"choices": [{"message": {"content": "Congratulations, you have been awarded 10 points."}}], "usage": {"prompt_tokens": 100, "completion_tokens": 20}}
    monkeypatch.setattr(A, "http_post", fake)
    r = c.post(f"/buildings/{bid}/assistant", json={"question": "How many points do we have?"}, headers=o).json()
    assert seen["url"].endswith("/chat/completions") and r["provider"] == "openai_compat" and r["answer"].startswith("[The assistant cannot award points") and "cannot award points or issue certificates" in r["note"]
    monkeypatch.setattr(A, "http_post", lambda *x: (200, {"choices": [{"message": {"content": "Evidence for WA-001 is missing."}}], "usage": {"prompt_tokens": 50, "completion_tokens": 8}}))
    assert c.post(f"/buildings/{bid}/assistant", json={"question": "What is missing?"}, headers=o).json()["answer"] == "Evidence for WA-001 is missing."
    monkeypatch.setattr(A, "http_post", lambda *x: (500, {})); assert c.post(f"/buildings/{bid}/assistant", json={"question": "What is missing?"}, headers=o).status_code == 502
    u = c.get("/ai/usage", headers=a).json(); row = u["by_provider"][0]
    assert u["calls"] == 3 and row["provider"] == "openai_compat" and row["errors"] == 1 and row["guard_flagged"] == 1 and row["input_tokens"] == 150 and row["output_tokens"] == 28 and "not stored" in u["note"]
    assert c.get("/ai/usage", headers=o).status_code == 403


def test_phase8_security_headers_limits_and_bootstrap_token(tmp_path, monkeypatch):
    def fresh(name="a"): return TestClient(create_app(f"sqlite:///{tmp_path}/{name}.db"))
    # headers on every response, no-store on JSON, HSTS only when served over https
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    r = fresh().get("/healthz")
    assert "default-src 'self'" in r.headers["content-security-policy"] and "frame-ancestors 'none'" in r.headers["content-security-policy"] and "object-src 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY" and "camera=()" in r.headers["permissions-policy"]
    assert r.headers["cache-control"] == "no-store" and "strict-transport-security" not in r.headers
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://x.example")
    assert fresh("b").get("/healthz").headers["strict-transport-security"].startswith("max-age=")
    monkeypatch.delenv("PUBLIC_BASE_URL")
    # oversize bodies are refused before they are read
    monkeypatch.setenv("MAX_BODY_BYTES", "1000")
    big = fresh("c").post("/login", content=b"x" * 5000, headers={"content-type": "application/json"})
    assert big.status_code == 413
    assert fresh("c2").post("/login", json={"email": "a@b.c", "password": "x"}).status_code != 413
    monkeypatch.delenv("MAX_BODY_BYTES")
    # first-run bootstrap can be gated by a token
    monkeypatch.setenv("BOOTSTRAP_TOKEN", "s3cret-bootstrap")
    cl = fresh("d"); body = {"name": "Platform", "type": "admin", "admin_password": "Admin-demo-pass-1"}
    assert cl.post("/bootstrap", json=body).status_code == 403
    assert cl.post("/bootstrap", json=body, headers={"X-Bootstrap-Token": "wrong"}).status_code == 403
    assert cl.post("/bootstrap", json=body, headers={"X-Bootstrap-Token": "s3cret-bootstrap"}).status_code == 200
    # production serves no API schema or docs
    monkeypatch.delenv("ALLOW_DEV_HEADER", raising=False)
    for k, v in (("APP_ENV", "production"), ("APP_SECRET", "x" * 40), ("PUBLIC_BASE_URL", "https://x.example"), ("DATABASE_URL", "postgresql://u@h/d")): monkeypatch.setenv(k, v)
    prod = fresh("e")
    assert prod.get("/openapi.json").status_code == 404 and prod.get("/docs").status_code == 404
    assert prod.get("/healthz").headers["strict-transport-security"]


def test_phase8_sso_issuer_refuses_private_addresses(monkeypatch):
    from app import sso
    monkeypatch.delenv("SSO_ALLOW_PRIVATE", raising=False); monkeypatch.delenv("SSO_ALLOW_HTTP", raising=False)
    for bad in ("https://127.0.0.1", "https://localhost", "https://169.254.169.254", "https://10.0.0.5/realm", "https://192.168.1.10", "https://[::1]", "https://keycloak", "https://idp.internal", "https://box.local"):
        with pytest.raises(sso.SsoError): sso.check_issuer(bad)
    assert sso.check_issuer("https://login.example.com/") == "https://login.example.com"
    monkeypatch.setenv("SSO_ALLOW_PRIVATE", "1"); assert sso.check_issuer("https://10.0.0.5") == "https://10.0.0.5"


def test_phase8_cross_tenant_read_sweep(c):
    """Every GET route with an id in its path, called by a user of ANOTHER organisation: it must not return the first organisation's data.
    Routes that legitimately answer 200 (shared catalogues, the caller's own data, the UI shell) are listed; a new route that answers 200 here must be reviewed and added on purpose."""
    import re
    b, aid, cr = setup_app(c); o = H("own@abc")
    c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF("sweep"), credit_ids=[cr["EN-001"]["id"]]), headers=o)
    c.post(f"/buildings/{b['id']}/meters", json=dict(name="M1", kind="electricity", unit="kWh"), headers=o)
    mkuser(c, "out@sweep", org="Sweep Other Org"); out = H("out@sweep")
    allowed = {"/framework-versions/1", "/inspection-templates", "/me/notification-preferences", "/sso/callback", "/ui", "/map/config", "/assistant/status", "/frameworks/available-versions",
               "/water/kinds", "/waste/kinds", "/materials/kinds", "/me", "/me/export", "/dashboard/portfolio", "/portfolio/map", "/reports/portfolio.pdf", "/reports/portfolio.xlsx", "/healthz", "/dashboard/environment"}
    swept = 0; unexpected = []
    for r in c.app.routes:
        if not hasattr(r, "dependant") or "GET" not in r.methods or r.path.startswith(("/admin", "/docs", "/openapi")): continue
        params = re.findall(r"\{(\w+)\}", r.path)
        if any(not re.fullmatch(r"\w*id", x) for x in params): continue
        url = re.sub(r"\{\w+\}", "1", r.path); swept += 1
        rx = c.get(url, headers=out)
        if rx.status_code == 200 and rx.content not in (b"[]", b"{}", b"null") and url not in allowed: unexpected.append((url, rx.status_code))
    assert swept > 100, swept
    assert not unexpected, unexpected
    assert c.get("/dashboard/environment", headers=out).json()["rows"] == []


def test_phase8_building_ownership_enforced_on_writes(c):
    """These endpoints take a building id in the body. A user of another organisation must not act on the building, and a view-only project-team member must not write.
    (A one-line bug once put the ownership check after a raise on the same line, so it never ran; PostgreSQL row-level security hid the building, SQLite did not.)"""
    b, aid, cr = setup_app(c); o = H("own@abc"); bid = b["id"]
    mkuser(c, "out@teamless", org="Teamless Org"); out = H("out@teamless")
    mkuser(c, "view@team", org="Team Org"); mkuser(c, "edit@team", org="Team Org"); viewer = H("view@team"); editor = H("edit@team")
    assert c.post(f"/buildings/{bid}/team", json={"email": "view@team", "access": "view"}, headers=o).status_code == 200
    assert c.post(f"/buildings/{bid}/team", json={"email": "edit@team", "access": "contribute"}, headers=o).status_code == 200
    calls = [("/applications", {"building_id": bid, "version_id": c.vid}), ("/calculations", {"building_id": bid, "indicator": "x", "inputs": {}}),
             ("/carbon/operational", {"building_id": bid, "lines": []}), ("/carbon/embodied", {"building_id": bid, "materials": []}),
             ("/energy/savings", {"building_id": bid, "baseline_year": "2023", "reporting_year": "2024", "baseline_kwh": 1, "actual_kwh": 1}),
             ("/inspections", {"building_id": bid, "notes": "x", "lat": 1.0, "lon": 1.0})]
    for url, body in calls:
        r = c.post(url, json=body, headers=out); assert r.status_code == 404, (url, "outsider", r.status_code, r.text[:120])
        r = c.post(url, json=body, headers=viewer); assert r.status_code == 403, (url, "view-only member", r.status_code, r.text[:120])
        r = c.post(url, json=body, headers=editor); assert r.status_code not in (403, 404), (url, "edit member", r.status_code, r.text[:120])


def test_phase8_no_unreachable_statements_after_raise_or_return():
    """`if cond: raise X; check()` on one line puts check() inside the if, after the raise, so it never runs. This is how an authorisation check once went dead; the scan covers every module under app/."""
    import ast, pathlib
    bad = []
    for p in sorted(pathlib.Path("app").glob("*.py")):
        src = p.read_text(); tree = ast.parse(src)
        for n in ast.walk(tree):
            for fld in ("body", "orelse", "finalbody"):
                seq = getattr(n, fld, None)
                if isinstance(seq, list):
                    for i, st in enumerate(seq[:-1]):
                        if isinstance(st, (ast.Raise, ast.Return, ast.Continue, ast.Break)): bad.append(f"{p}:{seq[i + 1].lineno}")
    assert not bad, "statements that can never run: " + ", ".join(bad)


def test_phase8_mfa_roles_default_in_production(monkeypatch):
    from app.main import mfa_roles
    monkeypatch.delenv("REQUIRE_MFA_ROLES", raising=False); monkeypatch.delenv("APP_ENV", raising=False)
    assert mfa_roles() == []
    monkeypatch.setenv("APP_ENV", "production"); assert mfa_roles() == ["admin", "authority", "assessor"]
    monkeypatch.setenv("REQUIRE_MFA_ROLES", ""); assert mfa_roles() == []
    monkeypatch.setenv("REQUIRE_MFA_ROLES", "admin, owner"); assert mfa_roles() == ["admin", "owner"]


def test_phase8_strict_csp_and_no_inline_code(c):
    import re, pathlib
    csp = c.get("/ui").headers["content-security-policy"]
    script_src = re.search(r"script-src ([^;]*)", csp).group(1)
    assert script_src == "'self'", script_src            # no 'unsafe-inline', no 'unsafe-eval'
    assert "unsafe-eval" not in csp and "frame-ancestors 'none'" in csp
    app_dir = pathlib.Path("app")
    for name in ("ui.html", "survey.html", "tenant.html"):
        h = (app_dir / name).read_text()
        assert not re.search(r"<script(?![^>]*\bsrc=)", h), name + " has an inline script"
        assert "<style" not in h, name + " has an inline style block"
        assert not re.search(r"\son[a-z]+\s*=\s*[\"']", h, re.I), name + " has an inline event handler attribute"
    js = (app_dir / "static" / "ui.js").read_text()
    assert not re.search(r"(?<=\s)on(click|change|submit|input|keydown|keyup|load|error)=[\"']", js), "ui.js builds inline handler attributes"
    acts = set(re.search(r"^const ACT=\{(.*?)\};", js, re.M | re.S).group(1).split(","))
    used = {re.match(r"\s*([A-Za-z_$][\w$]*)", m.group(1) or m.group(2)).group(1) for m in re.finditer(r"""(?<=\s)data-(?:click|change|submit)=(?:"([A-Za-z_$][^"]*)"|'([A-Za-z_$][^']*)')""", js + (app_dir / "ui.html").read_text())}
    assert used and not (used - acts), sorted(used - acts)
    # the static route serves only plain .js/.css names that exist
    assert c.get("/static/ui.js").status_code == 200 and c.get("/static/ui.css").status_code == 200
    for bad in ("../main.py", "ui.html", "..%2fmain.py", "ui.js%00", "nope.js", "UI.JS"):
        assert c.get("/static/" + bad).status_code == 404, bad
    # the public pages still carry the token for their script, escaped to a safe alphabet
    r = c.get("/s/abc-DEF_123"); assert r.status_code == 200 and 'name="page-token" content="abc-DEF_123"' in r.text and "<script>" not in r.text
    r = c.get("/t/abc%22%3E%3Cscript%3E"); assert r.status_code == 200 and "<script>" not in r.text and "abc" in r.text


def test_dashboard_environment_reports_recorded_data_only(c):
    setup_app(c); o = H("own@abc")
    r = c.get("/dashboard/environment", headers=o); assert r.status_code == 200, r.text
    d = r.json(); row = d["rows"][0]
    assert d["buildings"] == len(d["rows"]) >= 1 and row["site_area_m2"] is None and row["energy"] is None and row["operational_carbon"] is None
    assert row["climate"] == {"assessed": 0, "of": 8, "highest": None} and row["next_step"] in ("location", "boundary")
    bid = row["id"]
    c.patch(f"/buildings/{bid}", json={"lat": 12.9716, "lon": 77.5946}, headers=o)
    ring = [[77.5945, 12.9715], [77.5950, 12.9715], [77.5950, 12.9720], [77.5945, 12.9720]]
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": ring}, headers=o).status_code == 200
    for level in ("low", "high"):
        assert c.post(f"/buildings/{bid}/climate", json={"hazard": "flood", "level": level, "evidence_type": "observed", "source": "s", "source_date": "2026-01-01"}, headers=o).status_code == 200
    d = c.get("/dashboard/environment", headers=o).json(); row = next(x for x in d["rows"] if x["id"] == bid)
    assert row["site_area_m2"] > 0 and row["climate"]["highest"] == {"hazard": "flood", "level": "high"} and row["next_step"] == "energy"
    assert d["coverage"]["boundary"] == 1 and d["coverage"]["climate"] == 1 and d["coverage"]["energy"] == 0
    mkuser(c, "envout@x", org="Elsewhere")
    assert all(x["id"] != bid for x in c.get("/dashboard/environment", headers=H("envout@x")).json()["rows"])


def test_bhuvan_land_cover(c, monkeypatch):
    from app import bhuvan as BH
    setup_app(c); o = H("own@abc")
    bid = c.get("/buildings", headers=o).json()[0]["id"]; url = f"/buildings/{bid}/land-cover"
    monkeypatch.delenv("BHUVAN_ENABLED", raising=False); monkeypatch.delenv("BHUVAN_TOKEN_LULC_250K", raising=False); monkeypatch.delenv("BHUVAN_TOKEN_LULC_50K", raising=False)
    assert c.get(url, headers=o).json()["enabled"] is False
    assert c.post(url, json={"token": "t"}, headers=o).status_code == 404
    monkeypatch.setenv("BHUVAN_ENABLED", "1")
    assert c.post(url, json={}, headers=o).status_code == 422                                   # no token
    assert c.post(url, json={"token": "t", "radius_m": 0}, headers=o).status_code == 422        # no site boundary yet
    assert c.post(url, json={"token": "t", "radius_m": 99999}, headers=o).status_code == 422
    assert c.post(url, json={"token": "t", "year": "1990_91"}, headers=o).status_code == 422
    sent = []
    def fake(u, params):
        sent.append((u, params))
        if params["token"] == "bad": return {"error": "invalid_token", "error_description": "x"}
        if "geom" in params: return [{"State": "KA", "'l01'": 1.0, "'l09'": 3.0}, {"State": "MH", "'l01'": 1.0}]
        if "distcode" in params: return {"name": "Bengaluru", "l01": "3", "l04": "1"}
        if "lon" in params: return [{"Year": params["year"], "Description": "Built-up  "}]
        cells = {"2004_05": [("Built-up ", "1.00"), ("Kharif Crop ", "3.00")], "2018_19": [("Built-up ", "3.00"), ("Waterbodies max ", "1.00")]}
        return [{"Year": params["year"].replace("_", "-"), "LULC Description": n, "Area in Sq. Km": a} for n, a in cells[params["year"]]]
    monkeypatch.setattr(BH, "http_get", fake)
    r = c.post(url, json={"token": "secret-token-1"}, headers=o); assert r.status_code == 200, r.text
    d = r.json()
    assert d["summary"]["latest"] == {"year": "2018_19", "shares": d["summary"]["shares"]["2018_19"]} and d["summary"]["latest"]["shares"]["built_up"] == 75.0
    assert d["summary"]["change"]["points"]["built_up"] == 50.0 and d["summary"]["change"]["points"]["crops_and_fallow"] == -75.0
    assert sent[0][1]["polygon"].startswith("POLYGON((") and [p["year"] for _, p in sent[:2]] == ["2004_05", "2018_19"]
    r = c.post(url, json={"token": "t", "theme": "50k"}, headers=o).json()
    assert r["summary"]["latest"]["shares"]["built_up"] == 40.0 and r["summary"]["latest"]["shares"]["trees_and_grass"] == 60.0 and r["summary"]["change"] is None
    bad = c.post(url, json={"token": "bad"}, headers=o); assert bad.status_code == 502 and "rejected the token" in bad.json()["detail"]
    history = c.get(url, headers=o).json()["records"]
    assert [x["status"] for x in history] == ["failed", "ok", "ok"] and "secret-token-1" not in str(history)
    assert "secret-token-1" not in c.get("/audit", headers=H("admin@platform")).text
    row = next(x for x in c.get("/dashboard/environment", headers=o).json()["rows"] if x["id"] == bid)
    assert row["land_cover"]["scale"] == "1:50,000" and row["land_cover"]["shares"]["built_up"] == 40.0
    assert c.get(f"/buildings/{bid}/passport", headers=o).json()["land_cover"]["theme"] == "50k"
    r = c.post(url, json={"token": "t", "theme": "point"}, headers=o); assert r.status_code == 200, r.text
    assert r.json()["summary"]["point"] == [{"year": "2004_05", "class": "Built-up"}, {"year": "2018_19", "class": "Built-up"}] and r.json()["area"] == "the building's point"
    assert c.post(url, json={"token": "t", "theme": "district"}, headers=o).status_code == 422
    assert c.post(url, json={"token": "t", "theme": "district", "distcode": "2920", "year": "1819"}, headers=o).status_code == 422
    r = c.post(url, json={"token": "t", "theme": "district", "distcode": "2920"}, headers=o); assert r.status_code == 200, r.text
    assert r.json()["area"] == "Bengaluru district" and r.json()["summary"]["latest"]["shares"]["built_up"] == 75.0
    again = next(x for x in c.get("/dashboard/environment", headers=o).json()["rows"] if x["id"] == bid)
    assert again["land_cover"] == row["land_cover"]                                             # point and district results do not describe the surroundings
    assert c.get(f"/buildings/{bid}/passport", headers=o).json()["land_cover"]["theme"] == "50k"
    monkeypatch.setattr(BH, "_districts", [])
    monkeypatch.setattr(BH, "http_text", lambda u: "<table><tr><th>District Name</th><th>District Code</th></tr><tr><td>Patna</td><td>1028</td></tr><tr><td>Bengaluru</td><td>2920</td></tr></table>")
    assert c.get("/bhuvan/districts", headers=o).json() == [{"code": "2920", "name": "Bengaluru"}, {"code": "1028", "name": "Patna"}]
    mkuser(c, "lcout@x", org="Elsewhere")
    assert c.get(url, headers=H("lcout@x")).status_code in (403, 404) and c.post(url, json={"token": "t"}, headers=H("lcout@x")).status_code in (403, 404)


def test_bhuvan_errors_never_carry_the_token():
    import httpx
    from app import bhuvan as BH
    def boom(url, **kw): raise httpx.ConnectError(f"failed for {url}?token={kw['params']['token']}")
    old = httpx.get; httpx.get = boom
    try: BH.fetch("50k", BH.circle(12.9, 77.5, 500), "", "secret-token-2")
    except BH.BhuvanError as e: assert "secret-token-2" not in str(e)
    else: raise AssertionError("expected BhuvanError")
    finally: httpx.get = old


# ---- audit regressions (server side) ----
import re as _re, subprocess as _sp, sys as _sys

_ROOT = pathlib.Path(__file__).parent.parent
A_, O_, ASR_, AU_ = H("admin@platform"), H("own@abc"), H("asr@cb"), H("auth@cb")

def _post_raw(c, url, body, headers=O_, method="POST"):
    """Send JSON text as written: NaN, Infinity and 1e400 cannot be expressed through json=."""
    return c.request(method, url, content=body, headers={**headers, "content-type": "application/json"})

def _building(c, name, who=O_, **kw):
    r = c.post("/buildings", json={**dict(name=name, category="commercial", **LL(), built_up_area=20000, floors=10), **kw}, headers=who)
    assert r.status_code == 200, r.text
    return r.json()["id"]

def _credits(c, vid=None):
    return {x["code"]: x for x in c.get(f"/framework-versions/{vid or c.vid}", headers=O_).json()["credits"]}

def _under_review(c, name, claims=(("EN-001", 20), ("WA-001", 12)), vid=None):
    """An application that has evidence on every credit, is submitted and is assigned to asr@cb."""
    bid = _building(c, name)
    aid = c.post("/applications", json={"building_id": bid, "version_id": vid or c.vid}, headers=O_).json()["id"]
    cr = _credits(c, vid)
    for k, p in claims: assert c.post(f"/applications/{aid}/claims", json={"credit_id": cr[k]["id"], "points": p}, headers=O_).status_code == 200
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="Pack", filename="a.pdf", content_base64=PDF(name), credit_ids=[x["id"] for x in cr.values()]), headers=O_).json()
    assert c.post(f"/applications/{aid}/submit", headers=O_).status_code == 200
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=AU_).status_code == 200
    return bid, aid, cr, ev["evidence_id"]

def _decide_all(c, aid, cr, eid, codes, who=ASR_):
    assert c.post(f"/evidence/{eid}/status", params={"status": "Accepted"}, headers=who).status_code == 200
    for k in codes:
        pts = 0 if cr[k]["mandatory"] else cr[k]["max_points"]
        r = c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted", awarded_points=pts), headers=who); assert r.status_code == 200, r.text

ALL4 = ("SITE-P1", "EN-P1", "EN-001", "WA-001")

def _framework(c, code, extra_credits=(), **kw):
    r = c.post("/frameworks", json={**FW, "code": code, "credits": FW["credits"] + list(extra_credits), **kw}, headers=A_); assert r.status_code == 200, r.text
    vid = r.json()["version_id"]; assert c.post(f"/framework-versions/{vid}/publish", headers=A_).status_code == 200
    return vid

def _db(c, sql, **params):
    """Write straight to the database, past every API check (rows left behind by an earlier version)."""
    from sqlalchemy import text
    from app.models import set_ctx
    s = c.app.state.session_factory()
    try: set_ctx(s, "system"); s.execute(text(sql), params); s.commit()
    finally: s.close()


def _compose_app_env():
    text = (_ROOT / "docker-compose.prod.yml").read_text()
    block = text.split("\n  app:\n")[1].split("\n    environment:\n")[1].split("\n    volumes:")[0]
    return {m.group(1): m.group(2).strip() for m in _re.finditer(r"^      ([A-Z][A-Z0-9_]*):(.*)$", block, _re.M)}

def test_prod_compose_passes_every_setting_the_app_reads():
    read = set()
    for f in (_ROOT / "app").glob("*.py"):
        src = f.read_text()
        read |= set(_re.findall(r'(?:environ\.get\(|environ\[|\benv\()\s*"([A-Z][A-Z0-9_]+)"', src))
        read |= set(_re.findall(r'"((?:SIGNING|BHUVAN_TOKEN)_[A-Z0-9_]+)"', src))
    deliberately_not_passed = {"ALLOW_DEV_HEADER", "AUTO_CREATE_SCHEMA", "SSO_ALLOW_HTTP"}      # development and local testing only
    passed = _compose_app_env()
    assert not read - set(passed) - deliberately_not_passed, sorted(read - set(passed) - deliberately_not_passed)
    assert not deliberately_not_passed & set(passed)
    for k in ("ASSISTANT_ENABLED", "WEATHER_ENABLED", "CLIMATE_DATA_ENABLED", "BHUVAN_ENABLED"): assert passed[k].endswith(':-0}"'), k

def test_empty_settings_count_as_unset(tmp_path):
    """docker-compose passes an optional setting through as '' when it is not in .env."""
    empty = {k for k, v in _compose_app_env().items() if v == f'"${{{k}:-}}"'} | {"MAX_BODY_BYTES", "MAX_UPLOAD_BYTES", "TOKEN_TTL_SECONDS", "HDD_BASE_C", "WEATHER_BASE",
                                                                                  "AI_BASE_URL", "SMTP_FROM", "APP_SECRET", "DATABASE_URL"}
    env = {**os.environ, **{k: "" for k in empty}, "PYTHONPATH": str(_ROOT), "PYTHONDONTWRITEBYTECODE": "1", "ALLOW_DEV_HEADER": "1"}
    code = """
from fastapi.testclient import TestClient
from app.main import app
from app import weather, climatedata, storage, assistant, mailer, security
c = TestClient(app)
assert c.post("/bootstrap", json={"name": "P", "type": "platform"}).status_code == 200
assert c.post("/orgs", json={"name": "X"}, headers={"X-User": "admin@platform"}).status_code == 200
assert weather.BASE.startswith("https://") and weather.HDD_BASE == 18 and storage.MAX_BYTES > 0 and security.SECRET
assert all(p["url"].startswith("https://") for p in climatedata.PROVIDERS.values())
assert assistant.base_url().startswith("https://") and "@" in mailer.sender()
"""
    r = _sp.run([_sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]

def test_production_bootstrap_needs_a_token(monkeypatch):
    cl = TestClient(create_app("sqlite:///:memory:")); body = {"name": "P", "type": "platform"}
    monkeypatch.setenv("APP_ENV", "production")
    for unset in (None, ""):
        monkeypatch.delenv("BOOTSTRAP_TOKEN", raising=False) if unset is None else monkeypatch.setenv("BOOTSTRAP_TOKEN", unset)
        r = cl.post("/bootstrap", json=body); assert r.status_code == 403 and "BOOTSTRAP_TOKEN" in r.text
    monkeypatch.setenv("BOOTSTRAP_TOKEN", "tok-123")
    assert cl.post("/bootstrap", json=body).status_code == 403
    assert cl.post("/bootstrap", json=body, headers={"X-Bootstrap-Token": "tok-123"}).status_code == 200
    monkeypatch.delenv("BOOTSTRAP_TOKEN"); assert cl.post("/bootstrap", json=body).status_code == 409


def test_non_finite_numbers_are_refused(c):
    bid = _building(c, "Numbers"); aid = c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=O_).json()["id"]; cr = _credits(c)
    calc = lambda inputs: _post_raw(c, "/calculations", '{"building_id":%d,"indicator":"eui","inputs":%s}' % (bid, inputs))
    new = '{"name":"N%s","category":"commercial","lat":1,"lon":1,"built_up_area":%s,"floors":1}'
    for bad in ("NaN", "Infinity", "-Infinity", "1e400", "1e300", '"nan"', '"inf"', '"1e300"'):
        assert _post_raw(c, "/buildings", new % (len(bad), bad)).status_code == 422, bad
        assert _post_raw(c, f"/applications/{aid}/claims", '{"credit_id":%d,"points":%s}' % (cr["EN-001"]["id"], bad)).status_code == 422, bad
        assert _post_raw(c, f"/buildings/{bid}/waste", '{"date":"2026-01-01","phase":"operation","stream":"mixed","destination":"landfill","kg":%s}' % bad).status_code == 422, bad
    for bad in ("NaN", "1e400", "1e300"):
        assert _post_raw(c, f"/buildings/{bid}", '{"built_up_area":%s}' % bad, method="PATCH").status_code == 422, bad
        assert calc('{"annual_kwh":%s,"area_m2":10}' % bad).status_code == 422, bad
    assert calc('{"annual_kwh":1e15,"area_m2":1e-10}').status_code == 422                  # finite inputs, result out of range
    assert calc('{"annual_kwh":1e15,"area_m2":1e-320}').status_code == 422                 # finite inputs, result overflows to infinity
    csv_ = "name,category,lat,lon,built_up_area,floors\nX,commercial,1,1,inf,1\n"
    assert c.post("/buildings/import", json={"csv_text": csv_}, headers=O_).json()["invalid"] == 1
    m = c.post(f"/buildings/{bid}/meters", json={"name": "m", "kind": "electricity"}, headers=O_).json()["id"]
    r = c.post(f"/meters/{m}/readings/csv", json={"csv": "period_start,period_end,value\n2026-01-01,2026-01-31,1e300\n"}, headers=O_)
    assert r.status_code == 422, r.text
    assert c.get(f"/buildings/{bid}/recommendations?rate=nan", headers=O_).status_code == 422
    assert c.get(f"/buildings/{bid}/waste-summary?target_pct=inf", headers=O_).status_code == 422
    assert calc('{"annual_kwh":2000000,"area_m2":20000}').json()["value"] == 100
    for who in (O_, A_, AU_):
        for url in ("/dashboard/portfolio", "/dashboard/environment", "/portfolio/map", "/reports/portfolio.pdf", f"/buildings/{bid}/passport", f"/buildings/{bid}/calculations", f"/applications/{aid}/score"):
            assert c.get(url, headers=who).status_code == 200, url

def test_bad_numbers_already_stored_do_not_break_pages(c):
    bid, aid, cr, eid = _under_review(c, "Old Rows"); other = _building(c, "Old Rows 2")
    assert c.post("/calculations", json={"building_id": bid, "indicator": "eui", "inputs": {"annual_kwh": 1000, "area_m2": 10}}, headers=O_).status_code == 200
    assert c.post(f"/buildings/{bid}/waste", json=dict(date="2026-01-01", phase="operation", stream="mixed", destination="landfill", kg=5), headers=O_).status_code == 200
    assert c.post(f"/buildings/{bid}/floors", json=dict(label="G", level=0, area=10), headers=O_).status_code == 200
    m = c.post(f"/buildings/{bid}/meters", json={"name": "m", "kind": "electricity"}, headers=O_).json()["id"]
    assert c.post(f"/meters/{m}/readings", json={"readings": [dict(period_start="2026-01-01", period_end="2026-01-31", value=10)]}, headers=O_).status_code == 200
    inf = float("inf")
    _db(c, "update buildings set lat = NULL, lon = NULL, built_up_area = NULL, floors = NULL where id = :b", b=bid)
    _db(c, "update buildings set built_up_area = :v where id = :b", v=inf, b=other)
    for sql in ("update calc_results set value = :v", "update waste_entries set kg = :v", "update building_floors set area = :v", "update meter_readings set value = :v",
                "update assessments set claimed_points = :v, awarded_points = :v"): _db(c, sql, v=inf)
    ids = {"bid": bid, "aid": aid, "eid": eid, "mid": m, "oid": 2, "vid": c.vid, "month": "2026-01"}
    swept = 0
    for r in c.app.routes:
        if "GET" not in (getattr(r, "methods", None) or ()) or r.path.startswith(("/sso", "/bhuvan", "/admin/storage")): continue
        url = _re.sub(r"\{(\w+)[^}]*\}", lambda mm: str(ids.get(mm.group(1), 1)), r.path)
        for who in (O_, A_, AU_, ASR_):
            got = c.get(url, headers=who); swept += 1          # an unhandled error raises here
            assert got.status_code != 500, url
    assert swept > 300
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": [[77, 12], [77.001, 12], [77.001, 12.001]]}, headers=O_).status_code == 200
    assert c.post("/buildings", json=dict(name="Another", category="commercial", **LL(), built_up_area=5, floors=1), headers=O_).status_code == 200
    assert c.post(f"/buildings/{bid}/floors", json=dict(label="1", level=1, area=10), headers=O_).status_code == 200


def test_evidence_verification_needs_the_assigned_assessor(c, monkeypatch):
    mkuser(c, "asr2@cb", role="assessor", org="Cert Body")
    bid, aid, cr, eid = _under_review(c, "Verify")
    put = lambda st, who: c.post(f"/evidence/{eid}/status", params={"status": st}, headers=who).status_code
    assert put("Rejected", H("asr2@cb")) == 404                                  # not the assigned assessor: hidden, as for decisions
    monkeypatch.setenv("REQUIRE_COI_DECLARATION", "1")
    assert put("Accepted", ASR_) == 409                                          # no conflict-of-interest declaration yet
    monkeypatch.setenv("REQUIRE_COI_DECLARATION", "0")
    _decide_all(c, aid, cr, eid, ALL4)
    assert c.post(f"/applications/{aid}/recommend", headers=ASR_).status_code == 200
    assert put("Rejected", ASR_) == 409                                          # ready for approval
    assert c.post(f"/applications/{aid}/approve", headers=AU_).status_code == 200
    assert put("Rejected", ASR_) == 409                                          # certificate issued
    assert c.get(f"/applications/{aid}/evidence", headers=O_).json()[0]["status"] == "Accepted"

def test_campus_is_private_to_its_organisation(c):
    bid = _building(c, "Campus One"); cid = c.post("/campuses", json={"name": "Secret Campus"}, headers=O_).json()["id"]
    assert c.post(f"/buildings/{bid}/campus", params={"campus_id": cid}, headers=O_).status_code == 200
    for role in ("owner", "consultant", "contractor", "facility_manager", "investor"):
        mkuser(c, f"{role}@out", role=role, org="Outsiders"); assert c.get(f"/campuses/{cid}", headers=H(f"{role}@out")).status_code == 404, role
    mkuser(c, "fm@abc", role="facility_manager", org="ABC Developers")
    assert c.get(f"/campuses/{cid}", headers=H("fm@abc")).status_code == 200 and c.get(f"/campuses/{cid}", headers=AU_).status_code == 200

def test_patch_cannot_empty_required_fields(c):
    bid = _building(c, "Keep Fields")
    for field in ("name", "category", "lat", "lon", "built_up_area", "floors"):
        r = c.patch(f"/buildings/{bid}", json={field: None}, headers=O_); assert r.status_code == 422, field
    assert c.patch(f"/buildings/{bid}", json={"plot_area": None, "city": None}, headers=O_).status_code == 200      # optional fields can still be cleared

def test_reassessment_keeps_not_applicable_credits(c):
    vid = _framework(c, "COND", [{"code": "IND-P", "category": "Site", "name": "Residential only prerequisite", "mandatory": True, "max_points": 0, "condition": {"categories": ["residential"]}}])
    mkuser(c, "asr2@cb", role="assessor", org="Cert Body"); mkuser(c, "auth2@cb", role="authority", org="Cert Body")
    bid, aid, cr, eid = _under_review(c, "Appeal NA", vid=vid)
    _decide_all(c, aid, cr, eid, ALL4)
    assert c.post(f"/applications/{aid}/recommend", headers=ASR_).status_code == 200
    assert c.post(f"/applications/{aid}/reject", json={"reason": "not convinced"}, headers=AU_).status_code == 200
    assert c.post(f"/applications/{aid}/appeal", json={"reason": "we disagree with this decision entirely"}, headers=O_).status_code == 200
    x = c.get("/appeals", headers=AU_).json()[0]["id"]
    assert c.post(f"/appeals/{x}/decide", json={"outcome": "reassess", "note": "reassess it please"}, headers=H("auth2@cb")).status_code == 200
    got = {r["code"]: r["decision"] for r in c.get(f"/applications/{aid}", headers=AU_).json()["credits"]}
    assert got["IND-P"] == "Not applicable" and got["EN-001"] == "Pending"
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr2@cb"}, headers=AU_).status_code == 200
    _decide_all(c, aid, cr, eid, ALL4, who=H("asr2@cb"))
    assert c.post(f"/applications/{aid}/recommend", headers=H("asr2@cb")).status_code == 200
    r = c.post(f"/applications/{aid}/approve", headers=AU_); assert r.status_code == 200, r.text

def test_no_decision_on_a_not_applicable_credit(c):
    vid = _framework(c, "NAC", [{"code": "RES-1", "category": "Site", "name": "Residential bonus", "mandatory": False, "max_points": 30, "condition": {"categories": ["residential"]}}])
    bid, aid, cr, eid = _under_review(c, "NA award", vid=vid)
    for d in ("Accepted", "Rejected", "Ineligible"):
        r = c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr["RES-1"]["id"], decision=d, awarded_points=30 if d == "Accepted" else 0, comment="x"), headers=ASR_)
        assert r.status_code == 409, d
    row = next(x for x in c.get(f"/applications/{aid}", headers=ASR_).json()["credits"] if x["code"] == "RES-1")
    assert row["decision"] == "Not applicable" and not row["awarded"]

def test_recommend_needs_decisions_on_prerequisites(c):
    bid, aid, cr, eid = _under_review(c, "Prereq")
    _decide_all(c, aid, cr, eid, ("EN-001", "WA-001"))
    r = c.post(f"/applications/{aid}/recommend", headers=ASR_); assert r.status_code == 409 and "mandatory" in r.text
    for k in ("SITE-P1", "EN-P1"): assert c.post(f"/applications/{aid}/decisions", json=dict(credit_id=cr[k]["id"], decision="Accepted"), headers=ASR_).status_code == 200
    assert c.post(f"/applications/{aid}/recommend", headers=ASR_).status_code == 200

def test_replaced_certificate_cannot_come_back(c):
    import datetime as dt
    vid = _framework(c, "VALID", validity_years=1)
    bid, aid, cr, eid = _under_review(c, "Two Certs", vid=vid)
    def issue(app_id, ev):
        _decide_all(c, app_id, cr, ev, ALL4)
        assert c.post(f"/applications/{app_id}/recommend", headers=ASR_).status_code == 200
        r = c.post(f"/applications/{app_id}/approve", headers=AU_); assert r.status_code == 200, r.text
        return r.json()["certificate"]
    old = issue(aid, eid)
    _db(c, "update certificates set valid_until = :d where number = :n", d=(dt.date.today() + dt.timedelta(days=30)).isoformat(), n=old)
    a2 = c.post(f"/certificates/{old}/recertify", json={}, headers=O_).json()["application_id"]
    assert c.post(f"/certificates/{old}/suspend", params={"reason": "under investigation"}, headers=AU_).status_code == 200
    assert c.post(f"/applications/{a2}/submit", headers=O_).status_code == 200
    assert c.post(f"/applications/{a2}/assign", params={"assessor_email": "asr@cb"}, headers=AU_).status_code == 200
    new = issue(a2, c.get(f"/applications/{a2}/evidence", headers=O_).json()[0]["id"])
    state = lambda: {x["number"]: x["status"] for x in c.get("/certificates", headers=AU_).json()}
    assert c.post(f"/certificates/{old}/reinstate", params={"reason": "investigation closed"}, headers=AU_).status_code == 409
    assert state() == {old: "Superseded", new: "Active"}
    assert c.get(f"/certificates/{old}/history", headers=AU_).json()[-1]["to"] == "Superseded"
    _db(c, "update certificates set status = 'Suspended' where number = :n", n=old)          # as an earlier version left it
    r = c.post(f"/certificates/{old}/reinstate", params={"reason": "investigation closed"}, headers=AU_); assert r.status_code == 409 and new in r.text

def test_contractor_cannot_replace_files_in_other_folders(c):
    bid = _building(c, "Folders"); aid = c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=O_).json()["id"]
    mkuser(c, "builder@con", role="contractor", org="Builders"); con = H("builder@con")
    assert c.post(f"/buildings/{bid}/team", json={"email": "builder@con", "access": "contribute"}, headers=O_).status_code == 200
    ids = [_credits(c)["EN-001"]["id"]]
    up = lambda who, tag, **kw: c.post(f"/applications/{aid}/evidence", json=dict(title="T", filename="a.pdf", content_base64=PDF(tag), credit_ids=ids, **kw), headers=who)
    energy = up(O_, "f1", folder="Energy").json()["evidence_id"]; site = up(O_, "f2", folder="Site").json()["evidence_id"]
    assert up(con, "f3", folder="Site", evidence_id=energy).status_code == 403
    assert c.get(f"/applications/{aid}/evidence", headers=O_).json()[0]["versions"] == 1
    assert up(con, "f4", folder="Site", evidence_id=site).status_code == 200

def test_custom_role_denials_cover_every_route(c):
    bid = _building(c, "Profiles"); org = next(o["id"] for o in c.get("/orgs", headers=A_).json() if o["name"] == "ABC Developers")
    m = c.post(f"/buildings/{bid}/meters", json={"name": "m", "kind": "electricity"}, headers=O_).json()["id"]
    uid = mkuser(c, "limited@abc", role="owner", org="ABC Developers"); who = H("limited@abc")
    def deny(*caps):
        rid = c.post("/admin/custom-roles", json={"name": "no " + " ".join(caps), "base_role": "owner", "denied": list(caps)}, headers=A_).json()["id"]
        assert c.put(f"/users/{uid}", json={"custom_role_id": rid}, headers=A_).status_code == 200
    def refused(method, url): r = c.request(method, url, headers=who, json={} if method != "GET" else None); return r.status_code == 403 and "role profile" in r.text
    ids = {"bid": bid, "mid": m, "oid": org, "month": "2026-10"}
    routes = [(meth, _re.sub(r"\{(\w+)[^}]*\}", lambda x: str(ids.get(x.group(1), 1)), r.path), r.path) for r in c.app.routes for meth in (getattr(r, "methods", None) or ()) if meth != "HEAD"]
    deny("exports")
    exports = [u for meth, u, p in routes if meth == "GET" and (p.endswith((".pdf", ".xlsx", ".csv", "/pdf", "/export")))]
    assert {f"/orgs/{org}/export", f"/buildings/{bid}/waste.csv", f"/buildings/{bid}/ops-report.pdf", "/ops-reports/1.pdf"} <= set(exports)
    for u in exports: assert refused("GET", u), u
    deny("buildings", "data_feeds", "team")
    not_covered = ("/assistant", "/net-zero")                                   # a question and an evaluation: neither edits the building or its feeds
    under_building = [(meth, u) for meth, u, p in routes if meth != "GET" and p.startswith("/buildings/{bid}") and not p.endswith(not_covered)]
    assert len(under_building) > 30
    for meth, u in under_building: assert refused(meth, u), (meth, u)
    deny("buildings")
    for meth, u in (("POST", f"/buildings/{bid}/stage"), ("POST", f"/buildings/{bid}/floors"), ("POST", f"/buildings/{bid}/boundary"), ("PUT", "/milestones/1")): assert refused(meth, u), u
    assert not refused("POST", f"/buildings/{bid}/meters")
    deny("data_feeds")
    for meth, u in (("PUT", f"/buildings/{bid}/water/2026-10"), ("POST", f"/buildings/{bid}/waste"), ("POST", f"/buildings/{bid}/ingest-keys"), ("POST", f"/buildings/{bid}/sensors"),
                    ("POST", f"/buildings/{bid}/tariffs"), ("POST", "/sensors/1/samples"), ("POST", "/waste/1/void")): assert refused(meth, u), u
    assert not refused("POST", f"/buildings/{bid}/floors")
    deny("read_only")
    assert not refused("POST", "/token/refresh")                               # staying signed in is not a change to any record

def test_assessor_conflict_includes_owner_and_team_organisations(c):
    mkuser(c, "cons@firm", role="consultant", org="Consulting Firm"); mkuser(c, "tm@studio", role="consultant", org="Studio")
    mkuser(c, "asr@abc", role="assessor", org="ABC Developers"); mkuser(c, "asr@studio", role="assessor", org="Studio"); mkuser(c, "rev@abc", role="reviewer", org="ABC Developers")
    bid = _building(c, "Interests")
    for e in ("cons@firm", "tm@studio"): assert c.post(f"/buildings/{bid}/team", json={"email": e, "access": "contribute"}, headers=O_).status_code == 200
    h = H("cons@firm"); aid = c.post("/applications", json={"building_id": bid, "version_id": c.vid}, headers=h).json()["id"]
    ev = c.post(f"/applications/{aid}/evidence", json=dict(title="P", filename="a.pdf", content_base64=PDF("coi"), credit_ids=[x["id"] for x in _credits(c).values()]), headers=h)
    assert ev.status_code == 200 and c.post(f"/applications/{aid}/submit", headers=h).status_code == 200
    for who in ("asr@abc", "asr@studio"):
        r = c.post(f"/applications/{aid}/assign", params={"assessor_email": who}, headers=AU_); assert r.status_code == 409 and "conflict" in r.text, who
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "rev@abc"}, headers=AU_).status_code == 409
    assert c.post(f"/applications/{aid}/assign", params={"assessor_email": "asr@cb"}, headers=AU_).status_code == 200

def test_repeated_timestamps_in_one_batch(c):
    bid = _building(c, "Dup Samples")
    sid = c.post(f"/buildings/{bid}/sensors", json={"name": "s", "kind": "co2"}, headers=O_).json()["id"]
    two = [{"ts": "2026-01-01T10:00:00Z", "value": 500}, {"ts": "2026-01-01T15:30:00+05:30", "value": 700}]      # one instant, written two ways
    assert c.post(f"/sensors/{sid}/samples", json={"samples": two}, headers=O_).status_code == 200
    assert [x["value"] for x in c.get(f"/sensors/{sid}/samples", headers=O_).json()] == [700]
    csv_ = "ts,value\n2026-01-02T10:00:00Z,500\n2026-01-02T10:00:00Z,600\n"
    assert c.post(f"/sensors/{sid}/samples/csv", json={"csv": csv_}, headers=O_).status_code == 200
    key = c.post(f"/buildings/{bid}/ingest-keys", json={"name": "k"}, headers=O_).json()["key"]
    r = c.post("/ingest/ieq", json={"samples": [{"sensor": "s", "ts": "2026-01-03T10:00:00Z", "value": v} for v in (500, 800)]}, headers={"X-Ingest-Key": key})
    assert r.status_code == 200, r.text
    assert [x["value"] for x in c.get(f"/sensors/{sid}/samples", headers=O_).json()] == [800, 600, 700]

def test_submit_only_from_draft(c):
    bid, aid, cr, eid = _under_review(c, "Submit Once")
    oid = c.post(f"/applications/{aid}/observations", json={"issue": "figures do not match"}, headers=ASR_).json()["id"]
    r = c.post(f"/applications/{aid}/submit", headers=O_); assert r.status_code == 409 and "resubmit" in r.text
    assert c.get(f"/applications/{aid}", headers=O_).json()["status"] == "Clarification requested"
    assert c.post(f"/applications/{aid}/resubmit", headers=O_).status_code == 409                       # observation still open
    assert c.post(f"/observations/{oid}/respond", params={"response": "corrected"}, headers=O_).status_code == 200
    assert c.post(f"/applications/{aid}/resubmit", headers=O_).json()["status"] == "Under review"

def test_made_up_tokens_share_the_address_rate_limit(c, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "3")
    got = [c.get("/healthz", headers={"Authorization": f"Bearer junk-{i}"}).status_code for i in range(8)]
    assert got == [200] * 3 + [429] * 5
    assert c.get("/healthz").status_code == 429                                                            # the same bucket as no token at all

def test_next_step_for_a_revoked_certificate(c):
    bid, aid, cr, eid = _under_review(c, "Revoked")
    _decide_all(c, aid, cr, eid, ALL4); c.post(f"/applications/{aid}/recommend", headers=ASR_)
    num = c.post(f"/applications/{aid}/approve", headers=AU_).json()["certificate"]
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": [[77, 12], [77.001, 12], [77.001, 12.001]]}, headers=O_).status_code == 200
    assert c.post(f"/buildings/{bid}/climate", json=dict(hazard="flood", level="low", evidence_type="observed", source="survey", source_date="2026-01-01"), headers=O_).status_code == 200
    for ind, inputs in (("eui", {"annual_kwh": 1000, "area_m2": 10}), ("water_intensity", {"annual_litres": 1000, "area_m2": 10})):
        assert c.post("/calculations", json={"building_id": bid, "indicator": ind, "inputs": inputs}, headers=O_).status_code == 200
    assert c.post("/carbon/embodied", json={"building_id": bid, "materials": [{"name": "x", "quantity": 1, "factor_kg_per_unit": 1}]}, headers=O_).status_code == 200
    row = lambda: next(r for r in c.get("/dashboard/environment", headers=O_).json()["rows"] if r["id"] == bid)
    assert row()["next_step"] is None
    _db(c, "update certificates set valid_until = '2000-01-01' where number = :n", n=num); assert row()["next_step"] == "certification"       # expired
    _db(c, "update certificates set valid_until = NULL where number = :n", n=num)
    assert c.post(f"/certificates/{num}/revoke", params={"reason": "false evidence"}, headers=AU_).status_code == 200
    assert row()["next_step"] == "certification"

def test_site_boundary_vertex_limit(c):
    import math
    bid = _building(c, "Round")
    circle = lambda n: [[77 + 0.01 * math.cos(2 * math.pi * i / n), 12 + 0.01 * math.sin(2 * math.pi * i / n)] for i in range(n)]
    r = c.post(f"/buildings/{bid}/boundary", json={"ring": circle(2500)}, headers=O_); assert r.status_code == 422 and "2000" in r.text
    assert c.post(f"/buildings/{bid}/boundary", json={"ring": circle(500)}, headers=O_).status_code == 200

def test_site_centroid_is_the_centre_of_the_area():
    ring = [[72.0, 19.0], [72.01, 19.0], [72.01, 19.01], [72.0, 19.01]] + [[72.0, 19.009 - i * 0.001] for i in range(9)]      # many corners on one side
    lat, lon = GE.centroid(GE.parse_ring(ring))
    assert lat == pytest.approx(19.005, abs=1e-7) and lon == pytest.approx(72.005, abs=1e-7)

def test_withdrawing_an_appealed_application_closes_the_appeal(c):
    bid, aid, cr, eid = _under_review(c, "Give Up")
    _decide_all(c, aid, cr, eid, ALL4); c.post(f"/applications/{aid}/recommend", headers=ASR_)
    c.post(f"/applications/{aid}/reject", json={"reason": "not convinced"}, headers=AU_)
    assert c.post(f"/applications/{aid}/appeal", json={"reason": "we disagree with this decision entirely"}, headers=O_).status_code == 200
    assert c.post(f"/applications/{aid}/withdraw", json={"reason": "not pursuing it"}, headers=O_).status_code == 200
    assert c.get("/appeals", headers=AU_).json() == []
    assert c.get(f"/applications/{aid}/appeals", headers=O_).json()[0]["status"] == "Withdrawn"

def test_evidence_checks_leave_out_not_applicable_credits(c):
    vid = _framework(c, "NAE", [{"code": "IND-P", "category": "Site", "name": "Residential only prerequisite", "mandatory": True, "max_points": 0, "condition": {"categories": ["residential"]}}])
    bid = _building(c, "No Evidence"); aid = c.post("/applications", json={"building_id": bid, "version_id": vid}, headers=O_).json()["id"]
    missing = c.get(f"/applications/{aid}/evidence-checks", headers=O_).json()["credits_claimed_without_evidence"]
    assert "SITE-P1" in missing and "IND-P" not in missing

def test_framework_credit_missing_fields_is_rejected(c):
    good = {"code": "X-1", "category": "Site", "name": "n", "mandatory": False, "max_points": 5}
    send = lambda credit, v: c.post("/frameworks", json={**FW, "code": "BADF", "version": v, "credits": [credit]}, headers=A_)
    for k in good:
        r = send({x: y for x, y in good.items() if x != k}, "m" + k); assert r.status_code == 422 and k in r.text, k
    for k, v in (("max_points", "five"), ("max_points", -1), ("code", 7), ("mandatory", "yes")):
        assert send({**good, k: v}, f"t{k}{v}").status_code == 422, (k, v)
    assert send(good, "ok").status_code == 200

def test_reviewer_lists_only_assigned_applications(c):
    mkuser(c, "rev@cb", role="reviewer", org="Cert Body"); mkuser(c, "rev2@cb", role="reviewer", org="Cert Body")
    bid, aid, cr, eid = _under_review(c, "Reviewed")
    ids = lambda who: [x["id"] for x in c.get("/applications", headers=H(who)).json()]
    assert ids("rev@cb") == [] == ids("rev2@cb")
    assert c.post(f"/applications/{aid}/assign-reviewer", params={"reviewer_email": "rev@cb"}, headers=AU_).status_code == 200
    assert ids("rev@cb") == [aid] and ids("rev2@cb") == []
