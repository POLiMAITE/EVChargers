from datetime import datetime, timezone

from connectors.at_econtrol import connector as at
from core import http
from core.schemas import STATUS

TABLE = b"""<p:payload xmlns:p="urn:p"><p:energyInfrastructureTable><p:energyInfrastructureSite id="S1">
<p:locationReference><p:_locationReferenceExtension><p:facilityLocation><p:address><p:postcode>1010</p:postcode>
<p:addressLine><p:type>street</p:type><p:text><p:values><p:value>Ring</p:value></p:values></p:text></p:addressLine>
<p:city><p:values><p:value>Wien</p:value></p:values></p:city></p:address></p:facilityLocation></p:_locationReferenceExtension>
<p:coordinatesForDisplay><p:latitude>48.2</p:latitude><p:longitude>16.3</p:longitude></p:coordinatesForDisplay></p:locationReference>
<p:operator><p:name><p:values><p:value>Op</p:value></p:values></p:name><p:organisationUnit><p:contactInformation><p:eMail>x@y.z</p:eMail>
</p:contactInformation></p:organisationUnit></p:operator>
<p:energyInfrastructureStation id="ST1"><p:refillPoint id="AT*1-rp"><p:connector><p:connectorType>iec62196T2COMBO</p:connectorType>
<p:maxPowerAtSocket>150000.0</p:maxPowerAtSocket></p:connector></p:refillPoint></p:energyInfrastructureStation>
</p:energyInfrastructureSite></p:energyInfrastructureTable></p:payload>"""
STATUS_XML = b"""<p:payload xmlns:p="urn:p"><p:energyInfrastructureSiteStatus><p:energyInfrastructureStationStatus>
<p:refillPointStatus><p:reference id="AT*1-rp"/><p:lastUpdated>2026-12-22T18:00:00.5+01:00</p:lastUpdated><p:status>charging</p:status>
</p:refillPointStatus></p:energyInfrastructureStationStatus></p:energyInfrastructureSiteStatus></p:payload>"""


def _fake(url, dest, **k):
    assert k["headers"]["Apikey"] == "clave-de-prueba" and "Referer" in k["headers"]
    body = TABLE if "table" in url else STATUS_XML
    dest.write_bytes(body)
    r = http.HttpResult(b"", 200, 1)
    r.nbytes = len(body)
    return r


def test_catalogo_y_estado_de_austria(monkeypatch):
    monkeypatch.setenv("AT_ECONTROL_API_KEY", "clave-de-prueba")
    monkeypatch.setattr(http, "stream_to_file", _fake)
    c = at.AtEControl()
    assert c.fetch_dynamic().data == {"AT*1-rp": (STATUS["CHARGING"], "charging", datetime(2026, 12, 22, 17, 0, tzinfo=timezone.utc))}
    row = c.fetch_static().data[0]
    assert (row["evse_id"], row["station_id"], row["lat"], row["lon"]) == ("AT*1-rp", "ST1", 48.2, 16.3)
    assert (row["operator"], row["address"], row["municipality"], row["max_power_kw"], row["current_type"]) == ("Op", "Ring", "Wien", 150.0, "DC")
    assert "x@y.z" not in str(row)
