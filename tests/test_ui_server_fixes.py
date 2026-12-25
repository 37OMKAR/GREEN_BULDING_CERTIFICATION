"""Server-side fixes the interface review asked for."""
from tests.test_e2e import c, H, setup_app, mkuser   # noqa: F401  (c is a fixture)

BROWSER = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


def test_verification_is_a_page_for_people_and_json_for_programs(c):   # noqa: F811
    r = c.get("/verify/<script>x", headers=BROWSER)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "No certificate with this number" in r.text
    assert "<script" not in r.text and "&lt;script&gt;x" in r.text and "script-src 'self'" in r.headers["content-security-policy"]
    assert c.get("/verify/NOPE").json() == {"valid": False}
    assert c.get("/static/verify.css").status_code == 200


def test_location_permission_and_map_tiles_in_the_security_headers(c, monkeypatch):   # noqa: F811
    monkeypatch.delenv("MAP_TILE_URL", raising=False)
    h = c.get("/healthz").headers
    assert "geolocation=(self)" in h["permissions-policy"] and "img-src 'self' data: blob:;" in h["content-security-policy"]
    monkeypatch.setenv("MAP_TILE_URL", "https://tiles.example.org/{z}/{x}/{y}.png")
    assert "img-src 'self' data: blob: https://tiles.example.org;" in c.get("/healthz").headers["content-security-policy"]
    monkeypatch.setenv("MAP_TILE_URL", "https://evil.example; script-src *//{z}")
    assert "evil" not in c.get("/healthz").headers["content-security-policy"]


def test_names_and_emails_cannot_be_blank(c):   # noqa: F811
    b, _, _ = setup_app(c); o = H("own@abc"); a = H("admin@platform")
    assert c.post(f"/buildings/{b['id']}/meters", json={"name": "  ", "kind": "electricity"}, headers=o).status_code == 422
    assert c.post(f"/buildings/{b['id']}/sensors", json={"name": "", "kind": "co2"}, headers=o).status_code == 422
    assert c.post(f"/buildings/{b['id']}/ingest-keys", json={"name": " "}, headers=o).status_code == 422
    assert c.post("/orgs", json={"name": ""}, headers=a).status_code == 422
    oid = c.get("/orgs", headers=a).json()[0]["id"]
    for bad in ("", "   ", "no-at-sign", "a b@c"):
        assert c.post("/users", json={"email": bad, "role": "owner", "org_id": oid, "password": "long-enough-pw1"}, headers=a).status_code == 422, bad


def test_antimeridian_polygons_are_refused():
    import pytest
    from app.geo import parse_ring, GeoError
    with pytest.raises(GeoError): parse_ring([[179.9, 0], [-179.9, 0], [-179.9, 0.1]])


def test_land_cover_records_are_in_the_organisation_export(c, monkeypatch):   # noqa: F811
    import io, json, zipfile
    from app import bhuvan as BH
    b, _, _ = setup_app(c); a = H("admin@platform"); monkeypatch.setenv("BHUVAN_ENABLED", "1")
    monkeypatch.setattr(BH, "fetch", lambda theme, ring, year, token, get=None: ([{"year": "2018_19", "class": "Built-up", "area": 1.0}], "{}"))
    r = c.post(f"/buildings/{b['id']}/land-cover", json={"token": "t"}, headers=H("own@abc")); assert r.status_code == 200, r.text
    oid = c.get(f"/buildings/{b['id']}", headers=a).json()["org_id"]
    x = c.get(f"/orgs/{oid}/export", headers=a); assert x.status_code == 200, x.text
    rows = [json.loads(l) for l in zipfile.ZipFile(io.BytesIO(x.content)).read("data/land_cover.jsonl").splitlines()]
    assert len(rows) == 1 and rows[0]["building_id"] == b["id"]
