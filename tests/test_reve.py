import json
import pytest
from connectors.es_reve import connector as C


class FakeResp:
    def __init__(self, items, total_pages, status=200):
        self.content, self.status_code = json.dumps(items).encode(), status
        self.headers = {"total-pages": str(total_pages)}


class FakeClient:
    def __init__(self, pages, status=200):
        self.pages, self.status = pages, status
        self.calls = []
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def get(self, url, params=None):
        self.calls.append(params["page"])
        if self.status == 429:
            return FakeResp([], 1, 429)
        return FakeResp(self.pages[params["page"] - 1], len(self.pages))


def _patch(monkeypatch, client):
    monkeypatch.setenv("REVE_API_KEY", "k")
    monkeypatch.setattr(C, "PAUSE_S", 0)
    monkeypatch.setattr(C.httpx, "Client", lambda **kw: client)


def test_dynamic_mapea_booleano_y_pagina(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": True}], [{"evse_id": "B", "operational_status": False},
                                                                      {"evse_id": "C", "operational_status": None}]])
    _patch(monkeypatch, cl)
    f = C.EsReve().fetch_dynamic()
    assert cl.calls == [1, 2]
    assert f.data == {"A": (6, "true"), "B": (3, "false")}  # OPERATIONAL=6, OUT_OF_ORDER=3; el None se descarta


def test_429_aborta_sin_reintentar(monkeypatch):
    cl = FakeClient([[]], status=429)
    _patch(monkeypatch, cl)
    with pytest.raises(C.RateLimited):
        C.EsReve().fetch_dynamic()
    assert cl.calls == [1]


def test_sin_clave(monkeypatch):
    monkeypatch.delenv("REVE_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        C.EsReve().fetch_dynamic()


def test_static_extrae_filas(monkeypatch):
    loc = {"id": "L1", "cpo_name": "X", "address": "a", "postal_code": "41013", "city": "Sevilla", "region": "41",
           "coordinates": {"latitude": "37.35", "longitude": "-5.95"},
           "evses": [{"evse_id": "ES*X*1", "connectors": [{"standard": "T2", "power_type": "DC", "max_electric_power": 150000}]}]}
    _patch(monkeypatch, FakeClient([[loc]]))
    r = C.EsReve().fetch_static().data[0]
    assert r["evse_id"] == "ES*X*1" and r["max_power_kw"] == 150 and r["current_type"] == "DC" and r["lat"] == 37.35
