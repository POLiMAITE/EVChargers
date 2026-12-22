import json
from datetime import datetime, timezone

from connectors.dk_spirii import connector as dk
from core import http
from core.schemas import STATUS


def _v(x):
    return {"values": [{"lang": "da", "value": x}]}


TABLE = {"payload": [{"aegiEnergyInfrastructureTablePublication": {"energyInfrastructureTable": [{"energyInfrastructureSite": [{
    "idG": "site-1",
    "locationReference": {"locAreaLocation": {"coordinatesForDisplay": {"latitude": 55.7, "longitude": 12.5},
        "locLocationExtensionG": {"FacilityLocation": {"address": {"postcode": "2200", "city": _v("København N"),
            "addressLine": [{"type": {"value": "street"}, "text": _v("Nannasgade 28")}]}}}}},
    "operator": {"afacAnOrganisation": {"name": _v("Op")}},
    "energyInfrastructureStation": [{"idG": "station-1", "refillPoint": [{"aegiElectricChargingPoint": {
        "idG": "cp-1", "currentType": {"value": "ac"},
        "connector": [{"connectorType": {"value": "iec62196T2"}, "maxPowerAtSocket": 22000}]}}]}]}]}]}}]}
STATUSES = {"messageContainer": {"payload": [{"aegiEnergyInfrastructureStatusPublication": {"energyInfrastructureSiteStatus": [{
    "energyInfrastructureStationStatus": [{"refillPointStatus": [{"aegiElectricChargingPointStatus": {
        "lastUpdated": "2026-12-22T18:00:00.5Z", "reference": {"idG": "cp-1"}, "status": {"value": "occupied"}}}]}]}]}}]}}


def test_barre_todos_los_operadores_y_lee_catalogo_y_estado(monkeypatch):
    asked = []

    def fake(url, params=None, **k):
        asked.append(params["cpoId"])
        assert params["countryIsos"] == "DK"
        doc = TABLE if url.endswith("tables") else STATUSES
        return http.HttpResult(json.dumps(doc).encode(), 200, 1)

    monkeypatch.setattr(http, "get", fake)
    monkeypatch.setattr(dk, "PAUSE_S", 0)
    c = dk.DkSpirii()
    st = c.fetch_dynamic()
    assert asked == list(dk.CPO_IDS) and not st.notes
    assert st.data == {"cp-1": (STATUS["OCCUPIED"], "occupied", datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc))}
    row = c.fetch_static().data[0]
    assert (row["evse_id"], row["station_id"], row["lat"], row["operator"], row["address"]) == ("cp-1", "station-1", 55.7, "Op", "Nannasgade 28")
    assert (row["municipality"], row["max_power_kw"], row["current_type"], row["connector_types"]) == ("København N", 22.0, "AC", "iec62196T2")


def test_avisa_si_un_operador_llega_al_tope(monkeypatch):
    monkeypatch.setattr(http, "get", lambda url, **k: http.HttpResult(json.dumps(STATUSES).encode(), 200, 1))
    monkeypatch.setattr(dk, "PAUSE_S", 0)
    monkeypatch.setattr(dk, "PAGE_CAP", 1)
    assert "tope" in dk.DkSpirii().fetch_dynamic().notes["warning"]
