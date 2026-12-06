"""Agregador del Reino Unido (feeds OCPI de operadores): sin red, con respuestas OCPI simuladas (forma real de char.gy)."""
import json

import pytest

from connectors.uk_ocpi import connector as U
from core import http
from core.http import HttpResult


def evse(n, status="AVAILABLE", kw_v=230, kw_a=32):
    return {"uid": f"u{n}", "evse_id": f"GB*CGY*E*{n:05d}", "status": status,
            "connectors": [{"id": "1", "standard": "IEC_62196_T2", "power_type": "AC_1_PHASE", "max_voltage": kw_v, "max_amperage": kw_a, "tariff_ids": ["t1"]}]}


def loc(i, status="AVAILABLE", publish=True, lat="51.5", lon="-0.1", party="CGY"):
    return {"country_code": "GB", "party_id": party, "id": f"L{i}", "publish": publish, "name": f"Loc {i}", "address": "A", "city": "Haringey",
            "postal_code": "N1", "coordinates": {"latitude": lat, "longitude": lon}, "evses": [evse(i, status)],
            "operator": {"name": "char.gy"}, "opening_times": {"twentyfourseven": True}}


def _patch(monkeypatch, feeds, pages_by_url, total_by_url=None, status=200):
    monkeypatch.setattr(U, "PAUSE_S", 0)
    monkeypatch.setattr(U, "load_feeds", lambda: feeds)
    calls = []

    def fake_get(url, **kw):
        calls.append((url, kw.get("params"), kw.get("headers")))
        if status != 200:
            raise http.HttpStatusError(status, url)
        page = pages_by_url[url][kw["params"]["offset"] // kw["params"]["limit"]] if kw["params"]["offset"] // kw["params"]["limit"] < len(pages_by_url[url]) else []
        hdr = {"X-Total-Count": str((total_by_url or {}).get(url, sum(len(p) for p in pages_by_url[url])))}
        return HttpResult(json.dumps({"data": page, "status_code": 1000}).encode(), 200, 7, hdr)
    monkeypatch.setattr(U.http, "get", fake_get)
    return calls


F1 = {"id": "a", "name": "A", "enabled": True, "url": "https://a.test/locations", "auth": "none", "limit": 2}


def test_dinamico_y_estatico_con_paginacion_potencia_y_estados(monkeypatch):
    pages = {F1["url"]: [[loc(1, "AVAILABLE"), loc(2, "CHARGING")], [loc(3, "OUTOFORDER"), loc(4, "WORKING")]]}
    calls = _patch(monkeypatch, [F1], pages)
    c = U.UkOcpi()
    d = c.fetch_dynamic().data
    assert [calls[i][1]["offset"] for i in range(2)] == [0, 2]  # pagina por offset/limit hasta X-Total-Count
    assert d["GB*CGY*E*00001"] == (1, "AVAILABLE") and d["GB*CGY*E*00002"][0] == 5 and d["GB*CGY*E*00003"][0] == 3
    assert d["GB*CGY*E*00004"] == (0, "WORKING")  # estado no estandar de char.gy: UNKNOWN con el original guardado
    rows = c.fetch_static().data
    assert rows[0]["country"] == "GB" and rows[0]["operator"] == "char.gy" and abs(rows[0]["max_power_kw"] - 7.36) < 1e-6 and rows[0]["access_24h"] is True


def test_oculta_ubicaciones_no_publicadas_y_deduplica_entre_feeds(monkeypatch):
    f2 = {**F1, "id": "b", "url": "https://b.test/locations"}
    pages = {F1["url"]: [[loc(1), loc(2, publish=False)]], f2["url"]: [[loc(1), loc(5)]]}  # L1 llega por los dos feeds
    _patch(monkeypatch, [F1, f2], pages)
    d = U.UkOcpi().fetch_dynamic().data
    assert sorted(d) == ["GB*CGY*E*00001", "GB*CGY*E*00005"]


def test_barrido_incompleto_se_rechaza(monkeypatch):
    _patch(monkeypatch, [F1], {F1["url"]: [[loc(1)]]}, total_by_url={F1["url"]: 500})
    with pytest.raises(ValueError, match="incompleto"):
        U.UkOcpi().fetch_dynamic()


@pytest.mark.parametrize("code", [403, 429])
def test_403_y_429_se_tratan_como_cuota_agotada_y_activan_el_enfriamiento(monkeypatch, code):
    _patch(monkeypatch, [F1], {F1["url"]: [[loc(1)]]}, status=code)
    with pytest.raises(U.RateLimited) as e:
        U.UkOcpi().fetch_dynamic()
    assert e.value.status == 429


def test_autenticacion_por_token_y_basic_desde_variables_de_entorno(monkeypatch):
    ft = {**F1, "auth": "token", "env": "UK_TEST_TOKEN"}
    calls = _patch(monkeypatch, [ft], {ft["url"]: [[loc(1)]]})
    with pytest.raises(RuntimeError, match="UK_TEST_TOKEN"):
        U.UkOcpi().fetch_dynamic()  # sin la variable no se hace ninguna peticion
    assert calls == []
    monkeypatch.setenv("UK_TEST_TOKEN", "secreto")
    U.UkOcpi().fetch_dynamic()
    assert calls[0][2]["Authorization"] == "Token c2VjcmV0bw=="  # Token + base64
    fb = {**F1, "auth": "basic", "env": "UK_TEST_BASIC"}
    calls = _patch(monkeypatch, [fb], {fb["url"]: [[loc(1)]]})
    monkeypatch.setenv("UK_TEST_BASIC", "user:pass")
    U.UkOcpi().fetch_dynamic()
    assert calls[0][2]["Authorization"] == "Basic dXNlcjpwYXNz"


def test_feeds_yaml_valido_y_solo_char_gy_activo_de_momento():
    feeds = U.load_feeds.__wrapped__() if hasattr(U.load_feeds, "__wrapped__") else __import__("yaml").safe_load(open(U.HERE / "feeds.yaml", encoding="utf-8"))["feeds"]
    ids = [f["id"] for f in feeds]
    assert len(ids) == len(set(ids)) and "chargy" in ids
    activos = [f["id"] for f in feeds if f.get("enabled")]
    assert activos == ["chargy"]  # el resto necesita una solicitud al operador (docs/UK_OPERATORS.md)
    for f in feeds:
        assert f.get("auth") in ("none", "token", "basic")
        if f.get("auth") in ("token", "basic"):
            assert f["env"].startswith("UK_")  # las claves nunca van en el repositorio


def test_registrado_pero_fuera_de_los_ciclos_por_defecto():
    from jobs.run import REGISTRY
    c = REGISTRY["uk_ocpi"]
    assert c.slow and c.confirm_missing and c.cooldown_on_429 and c.country == "GB"
