"""Robustez ante datos malformados (auditoria 2026-12-19): un registro o una fuente rotos no deben tumbar capturas ni la web."""
import json

from connectors.fi_digitraffic import connector as FI
from connectors.lt_vialietuva.connector import _statuses
from connectors.ocpi_common import OcpiConnector
from core.http import HttpResult
from core.storage import LocalStorage


def test_finlandia_salta_registros_malformados_en_vez_de_abortar(monkeypatch):
    statuses = {"statuses": [{"evseId": "A", "status": "AVAILABLE"}, {"status": "CHARGING"}, "basura", {"evseId": None}]}
    feats = {"features": [
        {"properties": {"id": "L1", "evses": [{"id": "E1", "connectors": [{"powerType": "AC_3_PHASE", "maxElectricPower": "22000"}]},
                                              {"connectors": []}]}, "geometry": {"coordinates": [24.9, 60.1]}},
        {"properties": {"id": "L2", "evses": [{"id": "E2"}]}, "geometry": None},  # geometria nula: se salta
        {"properties": {"id": "L3", "evses": [{"id": "E3", "connectors": [{"standard": "X"}]}]}, "geometry": {"coordinates": [25, 61]}},
    ]}

    def fake(url, **kw):
        body = statuses if "statuses" in url else feats
        return HttpResult(json.dumps(body).encode(), 200, 5, {})
    monkeypatch.setattr(FI.http, "get", fake)
    c = FI.FiDigitraffic()
    f = c.fetch_dynamic()
    assert list(f.data) == ["A"] and f.notes["registros_saltados"] == 3
    rows = c.fetch_static().data
    by = {r["evse_id"]: r for r in rows}
    assert by["E1"]["max_power_kw"] == 22 and by["E1"]["current_type"] == "AC"        # potencia como cadena tolerada
    assert by["E3"]["current_type"] is None                                           # conectores sin powerType: no se inventa "AC"
    assert "E2" not in by and None in by                                              # sin geometria: saltada; EVSE sin id lo descarta clean_static


def test_current_type_no_inventa_ac_sin_dato():
    class C(OcpiConnector):
        name, country, layers = "x", "NL", ("static",)
        def _load(self, kind):
            loc = {"id": "L", "country_code": "NL", "coordinates": {"latitude": "52", "longitude": "5"},
                   "evses": [{"evse_id": "e1", "connectors": [{"standard": "IEC_62196_T2"}]},
                             {"evse_id": "e2", "connectors": [{"power_type": "AC_1_PHASE"}]},
                             {"evse_id": "e3", "connectors": [{"power_type": "DC"}]}]}
            return [loc], HttpResult(b"", 200, 1, {})
    by = {r["evse_id"]: r["current_type"] for r in C().fetch_static().data}
    assert by == {"e1": None, "e2": "AC", "e3": "DC"}


def test_lituania_slot_sin_id_no_colapsa():
    xml = (b'<root xmlns="x"><energyInfrastructureStationStatus id="S1"><refillPointStatus><status>AVAILABLE</status></refillPointStatus>'
           b'<refillPointStatus><status>CHARGING</status></refillPointStatus><refillPointStatus id="7"><status>REMOVED</status></refillPointStatus>'
           b'</energyInfrastructureStationStatus></root>')
    slots = _statuses(xml)["S1"]
    assert [s[0] for s in slots] == ["n0", "n1", "7"] and len({s[0] for s in slots}) == 3


def test_build_site_aisla_una_fuente_rota_y_check_stale_lo_senala(tmp_path, monkeypatch):
    from jobs import build_site as B
    from jobs.check_stale import main as stale
    real = B._day_tables

    def boom(storage, src, d):
        if src == "ie_tii":
            raise ValueError("parquet corrupto")
        return real(storage, src, d)
    monkeypatch.setattr(B, "_day_tables", boom)
    out = tmp_path / "site"
    B.build(LocalStorage(str(tmp_path / "data")), out)
    s = json.loads((out / "data" / "summary.json").read_text(encoding="utf-8"))
    assert "ie_tii" not in [e["id"] for e in s["sources"]] and "nl_ndw" in [e["id"] for e in s["sources"]]
    assert "parquet corrupto" in s["build_errors"]["ie_tii"]
    assert (out / "data" / "points.json").exists()
    assert stale(str(out / "data" / "summary.json")) == 1  # la omision nunca es silenciosa


def test_cada_publicacion_nombra_sus_ficheros_de_datos(tmp_path):
    """M10: la web pide los puntos y las series por el nombre que dice summary.json; nunca los de otra publicacion."""
    import hashlib

    from jobs.build_site import build
    st, out = LocalStorage(tmp_path / "d"), tmp_path / "o"
    (out / "data").mkdir(parents=True)
    (out / "data" / "points.0000000000.json").write_text("[]")  # resto de una generacion anterior
    build(st, out)
    files = json.loads((out / "data" / "summary.json").read_text(encoding="utf-8"))["files"]
    assert set(files) == {"series", "points"}
    for name, f in files.items():
        raw = (out / "data" / f).read_bytes()
        assert f == f"{name}.{hashlib.sha256(raw).hexdigest()[:10]}.json"
        assert raw == (out / "data" / f"{name}.json").read_bytes()                  # las pestanas abiertas con la version anterior siguen funcionando
        assert [p.name for p in (out / "data").glob(f"{name}.*.json")] == [f]
