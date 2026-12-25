"""Whole-life carbon adds only what is recorded and says what is missing."""
from app import wholelife as WL
from tests.test_e2e import c, H, setup_app, mkuser   # noqa: F401  (c is a fixture)


def test_stages_operation_and_missing_items():
    d = WL.build(130.0, {"A1-A3": 100.0, "A4": 30.0}, 10.0, 60, area_m2=1000)
    assert d["total_tco2e"] == 730.0 and d["kgco2e_per_m2"] == 730.0
    assert any(m.startswith("A5") for m in d["missing"]) and any(m.startswith("C1-C4") for m in d["missing"])
    d = WL.build(None, None, None, 60)
    assert d["total_tco2e"] is None and "operational carbon for one year" in d["missing"]
    assert WL.build(50.0, None, None, 60)["rows"][0] == {"stage": "embodied", "label": "Embodied carbon (stage split not stored)", "tco2e": 50.0}


def test_route_needs_the_annual_confirmation_and_follows_visibility(c):   # noqa: F811
    b, _, _ = setup_app(c); o = H("own@abc"); url = f"/buildings/{b['id']}/whole-life"
    r = c.post("/carbon/embodied", json={"building_id": b["id"], "materials": [{"name": "concrete", "quantity": 1000, "factor_kg_per_unit": 100, "stage": "A1-A3"}]}, headers=o)
    assert r.status_code == 200, r.text
    d = c.get(url + "?years=60&operational_is_annual=true", headers=o).json()
    assert d["total_tco2e"] == 100.0 and d["rows"][0]["tco2e"] == 100.0 and d["operational_record_tco2e"] is None
    assert c.get(url + "?years=5", headers=o).status_code == 422 and c.get(url, headers=o).status_code == 422
    mkuser(c, "wlout@x", org="Elsewhere")
    assert c.get(url + "?years=60", headers=H("wlout@x")).status_code in (403, 404)
