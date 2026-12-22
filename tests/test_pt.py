from connectors.pt_mobie import connector as pt
from core import http
from core.clean import coord_ok
from core.schemas import STATUS


def _site(sid):
    return f"""<p:energyInfrastructureSite id="{sid}"><p:locationReference><p:_locationReferenceExtension><p:facilityLocation>
<p:address><p:postcode>1000-001</p:postcode><p:addressLine><p:type>street</p:type><p:text><p:values><p:value>Rua A, 1</p:value>
</p:values></p:text></p:addressLine><p:city><p:values><p:value>Lisboa</p:value></p:values></p:city></p:address>
</p:facilityLocation></p:_locationReferenceExtension><p:pointByCoordinates><p:pointCoordinates><p:latitude>38.7</p:latitude>
<p:longitude>-9.1</p:longitude></p:pointCoordinates></p:pointByCoordinates></p:locationReference>
<p:operator><p:name><p:values><p:value>Op</p:value></p:values></p:name></p:operator>
<p:energyInfrastructureStation id="{sid}"><p:refillPoint id="1"><p:connector><p:connectorType>chademo</p:connectorType>
<p:maxPowerAtSocket>50000</p:maxPowerAtSocket></p:connector></p:refillPoint></p:energyInfrastructureStation>
</p:energyInfrastructureSite>"""


def _status(sid, value):
    return f"""<p:energyInfrastructureSiteStatus><p:reference id="{sid}"/><p:energyInfrastructureStationStatus>
<p:reference id="{sid}"/><p:refillPointStatus><p:reference id="1"/><p:status>{value}</p:status></p:refillPointStatus>
</p:energyInfrastructureStationStatus></p:energyInfrastructureSiteStatus>"""


def _xml(body):
    return f'<p:payload xmlns:p="urn:p">{body}</p:payload>'.encode()


def _fake(url, dest, **k):
    body = _xml(_site("A") + _site("B")) if url.endswith("evChargingInfra") else _xml(_status("A", "charging") + _status("B", "available"))
    dest.write_bytes(body)
    r = http.HttpResult(b"", 200, 1)
    r.nbytes = len(body)
    return r


def test_un_mismo_id_de_punto_en_dos_estaciones_no_se_mezcla(monkeypatch):
    monkeypatch.setattr(http, "stream_to_file", _fake)
    c = pt.PtMobie()
    assert c.fetch_dynamic().data == {"A/1": (STATUS["CHARGING"], "charging", None), "B/1": (STATUS["AVAILABLE"], "available", None)}
    rows = c.fetch_static().data
    assert [r["evse_id"] for r in rows] == ["A/1", "B/1"]
    r = rows[0]
    assert (r["lat"], r["lon"], r["operator"], r["address"], r["municipality"]) == (38.7, -9.1, "Op", "Rua A, 1", "Lisboa")
    assert (r["max_power_kw"], r["current_type"]) == (50.0, "DC")


def test_cajas_de_portugal_incluyen_islas():
    assert coord_ok("PT", 38.7, -9.1) and coord_ok("PT", 32.65, -16.9) and coord_ok("PT", 37.74, -25.67)
    assert not coord_ok("PT", 40.4, -3.7)
