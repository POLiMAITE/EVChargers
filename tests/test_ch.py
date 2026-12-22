"""Suiza (ich-tanke-strom.ch): API OCPI 2.3 del BFE desde el 2026-12-18. Todo con HTTP simulado (sin red)."""
import datetime as dt
import json

import pytest

from connectors.ch_ichtanke import connector as C
from core import schemas as S
from core.http import HttpResult

CPO = ("CH", "AAA")


def evse(uid, evse_id=None, status="AVAILABLE"):
    e = {"uid": uid, "status": status, "connectors": [{"standard": "IEC_62196_T2", "power_type": "DC", "max_electric_power": 50000}]}
    if evse_id:
        e["evse_id"] = evse_id
    return e


def loc(lid, evses, cc="CH", party="AAA", **kw):
    d = {"country_code": cc, "party_id": party, "id": lid, "publish": True, "address": "Calle 1\t", "city": "Zug ",
         "postal_code": "6300\t", "country": "CHE", "coordinates": {"latitude": "47.17", "longitude": "8.51"}, "evses": evses}
    d.update(kw)
    return d


def st(lid, uid, status, last, party="AAA"):
    return {"country_code": "CH", "party_id": party, "location_id": lid, "evse_uid": uid, "status": status, "last_updated": last}


def _patch(monkeypatch, loc_pages, status_pages, total=None, code=1000, status_page=2):
    """loc_pages / status_pages: lista de paginas. Devuelve la lista de (ruta, params) pedidos."""
    calls = []
    monkeypatch.setattr(C, "STATUS_PAGE", status_page)

    def fake_get(url, *, headers=None, params=None, timeout=120, retries=3):
        route = url.removeprefix(C.BASE)
        calls.append((route, dict(params or {})))
        if route == "locations":
            i = sum(1 for r, _ in calls if r == "locations") - 1
            page = loc_pages[i]
            hdr = {"X-Total-Count": str(total if total is not None else sum(len(p) for p in loc_pages))}
            if i + 1 < len(loc_pages):
                hdr["Link"] = '<https://x/ocpi/locations?offset=1>; rel="next"'
        else:
            i = sum(1 for r, _ in calls if r == "status") - 1
            page, hdr = status_pages[i], {}
        return HttpResult(json.dumps({"data": page, "status_code": code}).encode(), 200, 5, hdr)

    monkeypatch.setattr(C.http, "get", fake_get)
    return calls


def test_dinamico_cruza_status_con_catalogo_pagina_por_cursor_y_deduplica(monkeypatch):
    locs = [[loc("L1", [evse("u1", "CH*AAA*E1"), evse("u2")])], [loc("L2", [evse("u3", "CH*AAA*E1")])]]  # u2 sin evse_id; u3 duplica E1
    pages = [[st("L1", "u1", "AVAILABLE", "2026-12-19T09:00:00Z"), st("L1", "u2", "CHARGING", "2026-12-19T09:30:00Z"),
              st("L9", "uX", "CHARGING", "2026-12-19T09:10:00Z")],  # L9 no esta en el catalogo
             [st("L2", "u3", "BLOCKED", "2026-12-19T10:00:00.250Z")]]
    calls = _patch(monkeypatch, locs, pages)
    f = C.ChIchTankeStrom().fetch_dynamic()
    assert f.data["CH*AAA*E1"][:2] == (S.STATUS["OCCUPIED"], "BLOCKED")    # gana el last_updated mas reciente; status_raw se conserva
    assert f.data["CH*AAA*E1"][2] == dt.datetime(2026, 12, 19, 10, 0, 0, tzinfo=dt.timezone.utc)  # src_ts_utc declarado por la fuente (a segundos)
    assert f.data["u2"][:2] == (S.STATUS["CHARGING"], "CHARGING")            # sin evse_id se usa el uid (igual que la capa estatica)
    assert "uX" not in f.data and f.notes["estados_sin_catalogo"] == 1       # nunca se inventa un id
    assert [c for c in calls if c[0] == "locations"][1][1]["offset"] == 1    # sigue desde lo realmente recibido
    status_calls = [c[1] for c in calls if c[0] == "status"]
    assert status_calls[0]["date_from"] == C.STATUS_EPOCH
    assert status_calls[1]["date_from"] == "2026-12-19T09:25:00Z"            # max(last_updated) - 5 min de solape


def test_cobertura_baja_se_rechaza_como_parcial(monkeypatch):
    locs = [[loc("L1", [evse(f"u{i}", f"CH*AAA*E{i}") for i in range(10)])]]
    _patch(monkeypatch, locs, [[st("L1", "u0", "AVAILABLE", "2026-12-19T09:00:00Z")]])
    with pytest.raises(ValueError, match="parcial"):
        C.ChIchTankeStrom().fetch_dynamic()


def test_paginacion_incompleta_de_ubicaciones_se_rechaza(monkeypatch):
    _patch(monkeypatch, [[loc("L1", [evse("u1", "CH*AAA*E1")])]], [[]], total=500)
    with pytest.raises(ValueError, match="incompleta"):
        C.ChIchTankeStrom().fetch_dynamic()


def test_respuesta_ocpi_de_error_no_se_parsea(monkeypatch):
    _patch(monkeypatch, [[]], [[]], code=2001)
    with pytest.raises(ValueError, match="no valida"):
        C.ChIchTankeStrom().fetch_dynamic()


def test_status_vacio_se_rechaza(monkeypatch):
    _patch(monkeypatch, [[loc("L1", [evse("u1", "CH*AAA*E1")])]], [[]])
    with pytest.raises(ValueError, match="respuesta vacia"):
        C.ChIchTankeStrom().fetch_dynamic()


def test_cursor_que_no_avanza_aborta_en_vez_de_buclar(monkeypatch):
    locs = [[loc("L1", [evse("u1", "CH*AAA*E1")])]]
    calls = _patch(monkeypatch, locs, [[st("L1", "u1", "AVAILABLE", "2020-01-01T00:30:00Z")]] * 3, status_page=1)
    with pytest.raises(ValueError, match="no avanza"):
        C.ChIchTankeStrom().fetch_dynamic()
    assert sum(1 for c in calls if c[0] == "status") == 2   # la 1.a pagina avanza el cursor (00:30 - 5 min); la 2.a devuelve lo mismo y se detecta


def test_estatico_pais_de_la_fuente_y_texto_limpio(monkeypatch):
    locs = [[loc("L1", [evse("u1", "FR*073*EX1")], cc="FR", party="073", operator={"name": "EKZ"})]]  # CPO frances operando en Suiza
    _patch(monkeypatch, locs, [[]])
    f = C.ChIchTankeStrom().fetch_static()
    r = f.data[0]
    assert r["country"] == "CH" and r["evse_id"] == "FR*073*EX1" and r["operator"] == "EKZ"
    assert (r["address"], r["postcode"], r["municipality"]) == ("Calle 1", "6300", "Zug")
    assert r["max_power_kw"] == 50 and r["current_type"] == "DC" and (r["lat"], r["lon"]) == (47.17, 8.51)


def test_mapeo_ocpi_distingue_charging_y_codigo_nuevo_es_unknown():
    c = C.ChIchTankeStrom()
    esperado = {"AVAILABLE": "AVAILABLE", "CHARGING": "CHARGING", "BLOCKED": "OCCUPIED", "RESERVED": "RESERVED",
                "INOPERATIVE": "OUT_OF_ORDER", "OUTOFORDER": "OUT_OF_ORDER", "PLANNED": "UNKNOWN", "REMOVED": "UNKNOWN", "UNKNOWN": "UNKNOWN"}
    for raw, norm in esperado.items():
        assert c.normalize_status(raw) == S.STATUS[norm], raw
    assert c.normalize_status("ALGO_NUEVO") == S.STATUS["UNKNOWN"]


def test_tarifas_se_paginan_y_se_normalizan(monkeypatch):
    tar = [{"country_code": "CH", "party_id": "360", "id": "1459", "currency": "CHF", "last_updated": "2026-12-01T00:00:00Z",
            "elements": [{"price_components": [{"type": "ENERGY", "price": 0.5, "step_size": 1, "vat": 8.1}, {"type": "TIME", "price": 4.44, "step_size": 60, "vat": 8.1}],
                          "restrictions": {"start_time": "08:00", "end_time": "20:00"}}]},
           {"country_code": "FR", "party_id": "073", "id": "T2", "currency": "EUR", "elements": [{"price_components": [{"type": "FLAT", "price": 2.0}]}]}]
    pages = [[tar[0]], [tar[1]]]
    calls = []

    def fake_get(url, *, headers=None, params=None, timeout=120, retries=3):
        calls.append(dict(params))
        i = len(calls) - 1
        hdr = {"X-Total-Count": "2"}
        if i == 0:
            hdr["Link"] = '<https://x/ocpi/tariffs?offset=1>; rel="next"'
        return HttpResult(json.dumps({"data": pages[i], "status_code": 1000}).encode(), 200, 5, hdr)

    monkeypatch.setattr(C.http, "get", fake_get)
    assert "tariffs" in C.ChIchTankeStrom.layers
    f = C.ChIchTankeStrom().fetch_tariffs()
    assert [c["offset"] for c in calls] == [0, 1]
    a, b = f.data
    assert (a["tariff_id"], a["party_id"], a["currency"], a["price_energy_kwh"], a["price_time_h"], a["has_time_windows"]) == ("1459", "360", "CHF", 0.5, 4.44, True)
    assert (b["currency"], b["price_flat"], b["price_energy_kwh"]) == ("EUR", 2.0, None)  # moneda extranjera se conserva; nada se inventa
    assert a.get("tax_included") is None and '"vat":8.1' in a["elements_json"]               # el IVA queda en elements_json (precio OCPI sin IVA)


def test_cobertura_se_mide_con_umbral_bajo_porque_el_catalogo_crece_con_operadores_sin_tiempo_real(monkeypatch):
    """2026-12-21: catalogo 18.487 EVSE y 12.4k con estado (67 %) se rechazaba con el umbral de 0,7."""
    locs = [[loc("L1", [evse(f"u{i}", f"CH*AAA*E{i}") for i in range(10)])]]
    pages = [[st("L1", f"u{i}", "AVAILABLE", "2026-12-19T09:00:00Z") for i in range(6)]]   # 60 % con estado
    _patch(monkeypatch, locs, pages, status_page=100)
    f = C.ChIchTankeStrom().fetch_dynamic()
    assert len(f.data) == 6 and f.notes["evse_catalogo"] == 10


def test_el_cursor_avanza_aunque_haya_mas_de_5000_actualizaciones_por_hora(monkeypatch):
    """Con solape de 1 h el cursor retrocedia y se agotaban las paginas; con 5 min cada pagina avanza."""
    monkeypatch.setattr(C, "STATUS_PAGE", 2)
    locs = [[loc("L1", [evse(f"u{i}", f"CH*AAA*E{i}") for i in range(6)])]]
    # 3 paginas de 2 registros dentro de la misma hora (09:00-09:50): con 1 h de solape el 2.o cursor seria < al 1.o
    pages = [[st("L1", "u0", "AVAILABLE", "2026-12-19T09:00:00Z"), st("L1", "u1", "AVAILABLE", "2026-12-19T09:20:00Z")],
             [st("L1", "u2", "AVAILABLE", "2026-12-19T09:30:00Z"), st("L1", "u3", "CHARGING", "2026-12-19T09:40:00Z")],
             [st("L1", "u4", "AVAILABLE", "2026-12-19T09:50:00Z")]]
    calls = _patch(monkeypatch, locs, pages, status_page=2)
    f = C.ChIchTankeStrom().fetch_dynamic()
    assert sorted(f.data) == [f"CH*AAA*E{i}" for i in range(5)]
    assert [c[1]["date_from"] for c in calls if c[0] == "status"] == [C.STATUS_EPOCH, "2026-12-19T09:15:00Z", "2026-12-19T09:35:00Z"]
