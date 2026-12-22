import json

import pytest

from connectors.pl_eipa import connector as pl
from core import http
from core.schemas import STATUS

DATA = {
    "dynamic": [{"point_id": 1, "status": {"availability": 1, "status": 0, "ts": "2026-12-22T10:00:00+01:00"}}, {"point_id": 2}],
    "point": [{"id": 1, "station_id": 5, "charging_solutions": [{"mode": 4, "power": 50}], "connectors": [{"interfaces": [2], "power": 50}]}],
    "station": [{"id": 5, "type": "E", "pool_id": 9, "location": {"province": "P"}}],
    "pool": [{"id": 9, "latitude": 52.2, "longitude": 21.0, "operator_id": 3, "city": "Warszawa", "street": "Ulica", "house_number": "1"}],
    "operator": [{"id": 3, "name": "Op", "email": "x@y.z"}],
    "dictionary": {"charging_mode": [{"id": 4, "name": "Mode4-DC"}], "connector_interface": [{"id": 2, "name": "CHADEMO"}]},
}


def _fake(url, **k):
    assert k["retries"] == 1
    name = url.split("/")[-2]
    return http.HttpResult(json.dumps(DATA[name] if name == "dictionary" else {"data": DATA[name]}).encode(), 200, 1)


def test_catalogo_y_estado_de_polonia(monkeypatch):
    monkeypatch.setenv("PL_EIPA_TOKEN", "clave-de-prueba")
    monkeypatch.setattr(http, "get", _fake)
    c = pl.PlEipa()
    dyn = c.fetch_dynamic().data
    assert dyn["PL-EIPA-1"][:2] == (STATUS["OCCUPIED"], "1|0") and dyn["PL-EIPA-1"][2].hour == 9
    assert dyn["PL-EIPA-2"] == (STATUS["UNKNOWN"], "", None)
    row = c.fetch_static().data[0]
    assert (row["lat"], row["operator"], row["max_power_kw"], row["current_type"], row["connector_types"]) == (52.2, "Op", 50.0, "DC", "CHADEMO")
    assert "x@y.z" not in str(row)


def test_un_error_nunca_lleva_la_clave(monkeypatch):
    monkeypatch.setenv("PL_EIPA_TOKEN", "clave-de-prueba")

    def boom(url, **k):
        raise http.HttpStatusError(429, url)

    monkeypatch.setattr(http, "get", boom)
    with pytest.raises(pl.EipaError) as e:
        pl.PlEipa().fetch_dynamic()
    assert e.value.status == 429 and "clave-de-prueba" not in str(e.value) and e.value.__cause__ is None
