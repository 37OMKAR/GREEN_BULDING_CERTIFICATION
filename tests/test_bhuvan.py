"""Bhuvan connector: request shapes and parsing, against a fake service. Sample values follow live answers seen on 2026-12-25."""
import pytest
from app import bhuvan as BH

RING = BH.circle(12.9716, 77.5946, 2000)


def test_yearly_series_asks_one_year_at_a_time_and_normalises_the_year():
    asked = []
    def get(url, p):
        asked.append(p["year"]); y = p["year"].replace("_", "-")
        return [{"Year": y, "LULC Description": "Built-up      ", "Area in Sq. Km": 9.88}, {"Year": y, "LULC Description": "Deciduous Forest   ", "Area in Sq. Km": 0.35}]
    rows, raw = BH.fetch("250k", RING, "all", "t", get)
    assert asked == ["2004_05", "2018_19"] and len(raw) == 2
    s = BH.summarise(rows)
    assert s["years"] == ["2004_05", "2018_19"] and s["latest"]["shares"]["built_up"] == 96.6 and s["change"]["points"]["built_up"] == 0.0


def test_point_and_district_lookups():
    seen = []
    def get(url, p):
        seen.append(url.rsplit("/", 1)[-1])
        if "distcode" in p: return {"0": "Bengaluru", "name": "Bengaluru", "totalarea": "2190", "l01": "821.9   ", "l04": "588   ", "l07": "0.0   "}
        return [{"Year": "2004_05", "Description": "Built-up     "}]
    assert BH.fetch_point(12.9716, 77.5946, "2004_05", "t", get)[0] == "Built-up"
    name, rows, _ = BH.fetch_district("2920", "1112", "t", get)
    assert name == "Bengaluru" and [r["code"] for r in rows] == ["l01", "l04"]
    assert seen == ["curl_lulc250k_point.php", "curljson.php"]
    assert BH.fetch_point(1.0, 1.0, "2004_05", "t", lambda u, p: [])[0] is None


@pytest.mark.parametrize("code,year", [("29", "1112"), ("29a0", "1112"), ("2920", "1819")])
def test_district_input_is_checked_before_anything_is_sent(code, year):
    with pytest.raises(BH.BhuvanError):
        BH.fetch_district(code, year, "t", lambda u, p: pytest.fail("nothing should be sent"))


@pytest.mark.parametrize("error,words", [("invalid_token", "rejected the token"), ("insufficient_scope", "different Bhuvan service")])
def test_token_errors_are_explained_without_the_token(error, words):
    with pytest.raises(BH.BhuvanError) as e:
        BH.fetch("50k", RING, "", "secret-token", lambda u, p: {"error": error})
    assert words in str(e.value) and "secret-token" not in str(e.value)
