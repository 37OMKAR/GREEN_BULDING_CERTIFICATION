"""Printable passport: it must say "not recorded" rather than invent, and follow the building's visibility rules."""
import io
from pypdf import PdfReader
from app import passportpdf as PP
from tests.test_e2e import c, H, setup_app, mkuser   # noqa: F401  (c is a fixture)

EMPTY = {"building_id": "GB-1", "name": "A <Tower> & Co", "category": "commercial", "area": None, "stage": "design", "location": {"city": None, "state": None, "country": None, "lat": None, "lon": None, "climate_zone": None},
         "profile_completeness": 10, "missing_fields": ["pin_code"], "performance": "pending", "site_area_m2": None, "land_cover": None, "open_non_conformances": 0, "certification_history": []}


def text(pdf): return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def test_an_empty_building_prints_as_not_recorded_and_not_assessed():
    t = text(PP.build(EMPTY, {}))
    assert "Digital Building Passport" in t and "A <Tower> & Co" in t and "None issued on this platform" in t
    assert t.count("Not recorded") >= 8 and t.count("Not assessed") >= 8 and "Pin code" in t


def test_recorded_values_and_land_cover_are_printed():
    p = {**EMPTY, "performance": {"eui": {"value": 129.6, "unit": "kWh/m2/year", "basis": "measured", "period": "2025"}},
         "land_cover": {"radius_m": 1000, "latest": {"year": "2018_19", "shares": {"built_up": 95.5, "water_and_wetland": 4.5, "snow": 0}}}}
    t = text(PP.build(p, {"flood": "very_high"}))
    for words in ("129.60 kWh/m2/year", "very high", "95.5%", "2018-19", "Within 1000 m", "terms of use not verified"): assert words in t, words
    assert "Snow" not in t


def test_passport_pdf_route_follows_building_visibility(c):   # noqa: F811
    b, _, _ = setup_app(c)
    r = c.get(f"/buildings/{b['id']}/passport.pdf", headers=H("own@abc"))
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and "ABC Tower" in text(r.content)
    mkuser(c, "pdfout@x", org="Elsewhere")
    assert c.get(f"/buildings/{b['id']}/passport.pdf", headers=H("pdfout@x")).status_code in (403, 404)


def test_an_unassigned_assessor_cannot_send_a_location_outside(c, monkeypatch):   # noqa: F811
    from app import bhuvan as BH
    b, _, _ = setup_app(c); monkeypatch.setenv("BHUVAN_ENABLED", "1")
    monkeypatch.setattr(BH, "http_get", lambda u, p: (_ for _ in ()).throw(AssertionError("nothing may be sent")))
    mkuser(c, "stranger@cb", role="assessor", org="Certifying Body")
    r = c.post(f"/buildings/{b['id']}/land-cover", json={"token": "t"}, headers=H("stranger@cb")); assert r.status_code == 403, r.text
