#!/usr/bin/env python3
"""Fill a running instance with demo data: one user per role, and buildings at different stages.

    python scripts/seed_demo.py [http://127.0.0.1:8000]

DEMONSTRATION ONLY. Every demo account uses the password below and the framework is the invented SAMPLE one.
Do not run this against a real deployment."""
import base64, calendar, datetime as dt, json, pathlib, sys, urllib.error, urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
PW = "Demo-pass-1234"; ADMIN = "admin@platform"; ADMIN_PW = "Admin-demo-pass-1"
ROOT = pathlib.Path(__file__).resolve().parent.parent


def call(method, path, body=None, tok=None, ok=(200,), params=None):
    url = BASE + path + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, {"content-type": "application/json", **({"authorization": "Bearer " + tok} if tok else {})}, method=method)
    try:
        with urllib.request.urlopen(req) as r: raw = r.read(); code = r.status
    except urllib.error.HTTPError as e: raw = e.read(); code = e.code
    try: data = json.loads(raw)
    except Exception: data = {"raw": raw[:200].decode(errors="replace")}
    if code not in ok: raise SystemExit(f"{method} {path} -> {code}: {data}")
    return data


def login(email, pw=PW): return call("POST", "/login", {"email": email, "password": pw})["token"]


def pdf(tag): return base64.b64encode(b"%PDF-1.4 demo evidence " + tag.encode()).decode()


USERS = [  # email, role, organisation, who this person is in real life
    ("owner@demo", "owner", "Demo Developers Pvt Ltd", "Building owner / developer"),
    ("fm@demo", "facility_manager", "Demo Developers Pvt Ltd", "Facility manager (runs the building: meters, water, waste)"),
    ("architect@demo", "consultant", "Demo Design Consultancy", "Architect / green-building consultant (prepares the application)"),
    ("wireman@demo", "contractor", "Demo Site Contractors", "Site contractor, electrician / wireman (uploads site evidence, waste and materials)"),
    ("engineer@demo", "assessor", "Green Assessors Bureau", "Assessor engineer (verifies evidence and decides credits)"),
    ("reviewer@demo", "reviewer", "Green Assessors Bureau", "Technical reviewer (second check on technical applications)"),
    ("authority@demo", "authority", "Certification Authority", "Certifying authority (assigns, approves, suspends, revokes)"),
    ("regulator@demo", "regulator", "City Regulator", "Regulator (read-only oversight)"),
    ("investor@demo", "investor", "Demo Capital", "Investor / lender (view-only access to a building)"),
]


def main():
    r = call("POST", "/bootstrap", {"name": "Platform Operations", "type": "platform", "admin_password": ADMIN_PW}, ok=(200, 409))
    adm = login(ADMIN, ADMIN_PW)
    orgs = {o["name"]: o["id"] for o in call("GET", "/orgs", tok=adm)}
    for n in sorted({u[2] for u in USERS}):
        if n not in orgs: orgs[n] = call("POST", "/orgs", {"name": n, "type": "developer"}, tok=adm)["id"]
    for email, role, org, _ in USERS: call("POST", "/users", {"email": email, "role": role, "org_id": orgs[org], "password": PW}, tok=adm, ok=(200, 409))
    tok = {e: login(e) for e, *_ in USERS}; tok[ADMIN] = adm
    owner, arch, wire, eng, auth, fm = tok["owner@demo"], tok["architect@demo"], tok["wireman@demo"], tok["engineer@demo"], tok["authority@demo"], tok["fm@demo"]
    if any(b["name"] == "Demo Plaza" for b in call("GET", "/buildings", tok=owner)): print("Demo data is already present."); return table()
    fw = json.loads((ROOT / "data" / "sample_framework.json").read_text()); fw.pop("_note", None)
    vers = [v for f in call("GET", "/frameworks", tok=adm) if f["code"] == fw["code"] for v in f["versions"] if v["published"] and v["state"] == "in_force"]
    if vers: vid = vers[-1]["id"]
    else:
        vid = call("POST", "/frameworks", dict(fw, validity_years=3), tok=adm)["version_id"]; call("POST", f"/framework-versions/{vid}/publish", tok=adm)
    cr = {c["code"]: c["id"] for c in call("GET", f"/framework-versions/{vid}", tok=owner)["credits"]}
    # --- Building 1: Demo Plaza, fully certified ---
    b1 = call("POST", "/buildings", dict(name="Demo Plaza", category="commercial", lat=19.076, lon=72.877, built_up_area=12000, floors=12, city="Mumbai", state="Maharashtra"), tok=owner)["id"]
    for e, acc in (("architect@demo", "manage"), ("wireman@demo", "contribute"), ("investor@demo", "view")): call("POST", f"/buildings/{b1}/team", {"email": e, "access": acc}, tok=owner)
    app1 = call("POST", "/applications", {"building_id": b1, "version_id": vid}, tok=arch)["id"]
    for k, p in (("EN-001", 20), ("WA-001", 12), ("WS-001", 6)): call("POST", f"/applications/{app1}/claims", {"credit_id": cr[k], "points": p}, tok=arch)
    ids = [cr[k] for k in ("SITE-P1", "EN-P1", "EN-001", "WA-001", "WS-001")]
    ev1 = call("POST", f"/applications/{app1}/evidence", dict(title="Energy model and site plan", filename="energy-model.pdf", content_base64=pdf("plaza-1"), credit_ids=ids, folder="Energy"), tok=arch)["evidence_id"]
    call("POST", f"/applications/{app1}/evidence", dict(title="Electrical commissioning report (site electrician)", filename="commissioning.pdf", content_base64=pdf("plaza-2"), credit_ids=[cr["EN-P1"]], folder="Construction"), tok=wire)
    call("POST", f"/applications/{app1}/submit", tok=arch)
    call("POST", f"/applications/{app1}/assign", params={"assessor_email": "engineer@demo"}, tok=auth)
    call("POST", f"/applications/{app1}/conflict-declaration", {"conflict": False}, tok=eng)
    for e in call("GET", f"/applications/{app1}/evidence", tok=eng): call("POST", f"/evidence/{e['id']}/status", params={"status": "Accepted"}, tok=eng)
    for k, p in (("SITE-P1", 0), ("EN-P1", 0), ("EN-001", 18), ("WA-001", 12), ("WS-001", 6)): call("POST", f"/applications/{app1}/decisions", dict(credit_id=cr[k], decision="Accepted", awarded_points=p, comment="Demo review: evidence checked against the claim"), tok=eng)
    call("POST", f"/applications/{app1}/recommend", tok=eng); call("POST", f"/applications/{app1}/approve", tok=auth)
    # --- operations data for Demo Plaza (facility manager) ---
    m = {k: call("POST", f"/buildings/{b1}/meters", dict(name=n, kind=k), tok=fm)["id"] for k, n in (("electricity", "Grid"), ("solar", "Rooftop PV"), ("water", "Mains"))}
    today = dt.date.today(); y, mo = today.year, today.month; months = []
    for _ in range(12):
        mo -= 1
        if mo == 0: y, mo = y - 1, 12
        months.append((y, mo))
    for k, base in (("electricity", 90000), ("solar", 30000), ("water", 600)):
        rows = [dict(period_start=f"{y}-{mo:02d}-01", period_end=f"{y}-{mo:02d}-{calendar.monthrange(y, mo)[1]}", value=base * (1 + 0.08 * (i % 3))) for i, (y, mo) in enumerate(reversed(months))]
        call("POST", f"/meters/{m[k]}/readings", {"readings": rows}, tok=fm)
    call("POST", f"/buildings/{b1}/consumption/record-indicators", tok=fm)
    mk = lambda y_, m_: f"{y_}-{m_:02d}"
    for (y_, m_) in months[:3]:
        call("PUT", f"/buildings/{b1}/water/{mk(y_, m_)}", {"values": {"municipal": 380, "rainwater": 70, "recycled_onsite": 150, "flushing": 300, "domestic": 150, "cooling": 110, "irrigation": 40, "wastewater_generated": 420, "wastewater_treated": 420, "treated_reused": 190, "treated_discharged": 230}}, tok=fm)
    for stream, dest, kg, t in (("paper_cardboard", "recycled", 900, "WB-101"), ("organic", "recovered", 600, "WB-102"), ("mixed", "landfill", 150, "WB-103"), ("e_waste", "recycled", 40, "MAN-77")):
        call("POST", f"/buildings/{b1}/waste", dict(date=today.isoformat(), phase="operation", stream=stream, destination=dest, kg=kg, hauler="CityHaul", ticket_ref=t), tok=fm)
    call("POST", "/materials", dict(name="Ready-mix concrete M30", category="concrete", unit="m3", gwp_a1_a3=300, gwp_a4=15, density_kg_m3=2400, recycled_content_pct=10), tok=adm, ok=(200, 409))
    call("POST", "/materials", dict(name="Rebar B500 (supplier EPD)", category="steel", unit="kg", gwp_a1_a3=0.9, source="epd", epd_number="EPD-DEMO-1", epd_valid_until=f"{today.year + 3}-12-31", epd_verified=True, supplier="DemoSteel", recycled_content_pct=90), tok=arch, ok=(200, 409))
    for mat in call("GET", "/materials", tok=wire)[:2]: call("POST", f"/buildings/{b1}/materials", dict(material_id=mat["id"], quantity=1500 if mat["unit"] == "m3" else 80000, element="structure"), tok=wire)
    # --- Building 2: Demo Tower, a draft with deliberate evidence gaps ---
    b2 = call("POST", "/buildings", dict(name="Demo Tower", category="commercial", lat=18.52, lon=73.856, built_up_area=8000, floors=8, city="Pune", state="Maharashtra"), tok=owner)["id"]
    call("POST", f"/buildings/{b2}/team", {"email": "architect@demo", "access": "manage"}, tok=owner)
    app2 = call("POST", "/applications", {"building_id": b2, "version_id": vid}, tok=arch)["id"]
    call("POST", f"/applications/{app2}/claims", {"credit_id": cr["EN-001"], "points": 15}, tok=arch)
    call("POST", f"/applications/{app2}/evidence", dict(title="Old energy audit (expired)", filename="audit.pdf", content_base64=pdf("tower-1"), credit_ids=[cr["EN-001"]], expires_on="2020-01-01"), tok=arch)
    # --- Building 3: Demo Heights, submitted and waiting for the assessor ---
    b3 = call("POST", "/buildings", dict(name="Demo Heights", category="residential", lat=12.97, lon=77.59, built_up_area=15000, floors=18, city="Bengaluru", state="Karnataka"), tok=owner)["id"]
    app3 = call("POST", "/applications", {"building_id": b3, "version_id": vid}, tok=owner)["id"]
    call("POST", f"/applications/{app3}/claims", {"credit_id": cr["WA-001"], "points": 10}, tok=owner)
    call("POST", f"/applications/{app3}/evidence", dict(title="Water plan", filename="water.pdf", content_base64=pdf("heights-1"), credit_ids=[cr[k] for k in ("SITE-P1", "EN-P1", "WA-001")]), tok=owner)
    call("POST", f"/applications/{app3}/submit", tok=owner)
    print("Demo data created."); table()


def table():
    print(f"\nOpen {BASE}/ui and sign in. Password for every demo account: {PW}   (admin: {ADMIN} / {ADMIN_PW})\n")
    for e, role, org, who in USERS: print(f"  {e:<18} {role:<17} {who}")


if __name__ == "__main__": main()
