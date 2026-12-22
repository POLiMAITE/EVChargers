import json

from connectors.lu_chargy import connector as lu
from core import http
from core.schemas import STATUS

DEV = {"id": 7, "name": "CP", "connectors": [{"id": 1, "maxchspeed": 22.080000000000002, "description": "CHARGING"},
                                             {"id": 2, "maxchspeed": 22, "description": "OFFLINE"}]}
KML = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><address>Rue 1</address><ExtendedData>
<Data name="chargingdevice"><value>{json.dumps(DEV)}</value></Data><Data name="chargingdevice"><value>roto</value></Data>
</ExtendedData><Point><coordinates>6.13,49.61,0</coordinates></Point></Placemark></Document></kml>""".encode()
META = json.dumps({"resources": [{"format": "kml", "url": "https://my.chargy.lu/kml?API-KEY=abc"}]}).encode()


def _fake(url, **k):
    return http.HttpResult(META if "data.public.lu" in url else KML, 200, 1)


def test_estado_y_catalogo_de_chargy(monkeypatch):
    monkeypatch.setattr(http, "get", _fake)
    c = lu.LuChargy()
    assert c.fetch_dynamic().data == {"LU-CHARGY-1": (STATUS["CHARGING"], "CHARGING"), "LU-CHARGY-2": (STATUS["UNKNOWN"], "OFFLINE")}
    row = c.fetch_static().data[0]
    assert (row["lat"], row["lon"], row["max_power_kw"], row["station_id"]) == (49.61, 6.13, 22.08, "7")
