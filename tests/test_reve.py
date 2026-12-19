import json
import pytest
from connectors.es_reve import connector as C


class FakeResp:
    def __init__(self, items, total_pages, status=200, total=None):
        self.content, self.status_code = json.dumps(items).encode(), status
        self.headers = {"total-pages": str(total_pages)}
        if total is not None:
            self.headers["total-count"] = str(total)


class FakeClient:
    def __init__(self, pages, status=200, bad_keys=()):
        self.pages, self.status, self.bad_keys = pages, status, set(bad_keys)
        self.total = sum(len(p) for p in pages)  # total-count coherente por defecto
        self.calls, self.key = [], None
    def close(self): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def get(self, url, params=None):
        self.calls.append((self.key, params["page"]) if self.bad_keys else params["page"])
        if self.key in self.bad_keys:
            return FakeResp([], 1, 401)
        if self.status == 429:
            return FakeResp([], 1, 429)
        return FakeResp(self.pages[params["page"] - 1], len(self.pages), total=self.total)


def _patch(monkeypatch, client):
    monkeypatch.setenv("REVE_API_KEY", "k")
    monkeypatch.setattr(C, "PAUSE_S", 0)

    def make(**kw):
        client.key = kw["headers"]["x-api-key"]
        return client
    monkeypatch.setattr(C.httpx, "Client", make)


def test_dynamic_mapea_booleano_y_pagina(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": True}], [{"evse_id": "B", "operational_status": False},
                                                                      {"evse_id": "C", "operational_status": None}]])
    _patch(monkeypatch, cl)
    f = C.EsReve().fetch_dynamic()
    assert cl.calls == [1, 2]
    assert {k: v[:2] for k, v in f.data.items()} == {"A": (6, "true"), "B": (3, "false"), "C": (0, "null")}  # OPERATIONAL=6, OUT_OF_ORDER=3


def test_429_aborta_sin_reintentar(monkeypatch):
    cl = FakeClient([[]], status=429)
    _patch(monkeypatch, cl)
    with pytest.raises(C.RateLimited):
        C.EsReve().fetch_dynamic()
    assert cl.calls == [1]


def test_sin_clave(monkeypatch):
    for n in ("REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3"):
        monkeypatch.delenv(n, raising=False)
    with pytest.raises(RuntimeError):
        C.EsReve().fetch_dynamic()


def test_static_extrae_filas(monkeypatch):
    loc = {"id": "L1", "cpo_name": "X", "address": "a", "postal_code": "41013", "city": "Sevilla", "region": "41",
           "coordinates": {"latitude": "37.35", "longitude": "-5.95"},
           "evses": [{"evse_id": "ES*X*1", "connectors": [{"standard": "T2", "power_type": "DC", "max_electric_power": 150000}]}]}
    _patch(monkeypatch, FakeClient([[loc]]))
    r = C.EsReve().fetch_static().data[0]
    assert r["evse_id"] == "ES*X*1" and r["max_power_kw"] == 150 and r["current_type"] == "DC" and r["lat"] == 37.35


def test_failover_solo_ante_401_y_repite_la_pagina(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": True}]], bad_keys={"k1"})
    monkeypatch.setenv("REVE_API_KEY_2", "k2")
    _patch(monkeypatch, cl)
    monkeypatch.setenv("REVE_API_KEY", "k1")
    f = C.EsReve().fetch_dynamic()
    assert cl.calls == [("k1", 1), ("k2", 1)] and {k: v[:2] for k, v in f.data.items()} == {"A": (6, "true")}


def test_429_no_cambia_de_clave(monkeypatch):
    cl = FakeClient([[]], status=429)
    monkeypatch.setenv("REVE_API_KEY_2", "k2")
    _patch(monkeypatch, cl)
    with pytest.raises(C.RateLimited):
        C.EsReve().fetch_dynamic()
    assert cl.calls == [1]


def test_todas_las_claves_invalidas_falla(monkeypatch):
    cl = FakeClient([[]], bad_keys={"k1", "k2"})
    monkeypatch.setenv("REVE_API_KEY_2", "k2")
    _patch(monkeypatch, cl)
    monkeypatch.setenv("REVE_API_KEY", "k1")
    with pytest.raises(C.HttpStatusError):
        C.EsReve().fetch_dynamic()


def test_dynamic_guarda_ts_de_la_fuente(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": False, "last_operational_status_updated": "2026-11-30T10:35:38.852Z"}]])
    _patch(monkeypatch, cl)
    v = C.EsReve().fetch_dynamic().data["A"]
    assert v[:2] == (3, "false") and v[2].isoformat() == "2026-11-30T10:35:38+00:00"


def test_barrido_incompleto_se_rechaza(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": True}]])
    cl.total = 100  # la cabecera dice 100 y solo llega 1
    _patch(monkeypatch, cl)
    with pytest.raises(ValueError, match="incompleto"):
        C.EsReve().fetch_dynamic()


def test_barrido_casi_completo_se_acepta_pero_con_huecos_grandes_no(monkeypatch):
    # el feed cambia mientras se pagina: 997 de 1000 (99,7 %) es aceptable; 990 (99 %) no
    page = lambda n: [[{"evse_id": str(k), "operational_status": True} for k in range(n)]]
    cl = FakeClient(page(997)); cl.total = 1000; _patch(monkeypatch, cl)
    assert len(C.EsReve().fetch_dynamic().data) == 997
    cl = FakeClient(page(990)); cl.total = 1000; _patch(monkeypatch, cl)
    with pytest.raises(ValueError, match="incompleto"):
        C.EsReve().fetch_dynamic()


def test_sin_total_count_se_rechaza(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": True}]])
    cl.total = None
    _patch(monkeypatch, cl)
    with pytest.raises(ValueError, match="total-count"):
        C.EsReve().fetch_dynamic()


def test_sin_total_pages_se_rechaza(monkeypatch):
    class NoPages(FakeClient):
        def get(self, url, params=None):
            r = super().get(url, params)
            r.headers.pop("total-pages")
            return r
    cl = NoPages([[{"evse_id": "A", "operational_status": True}]])
    _patch(monkeypatch, cl)
    with pytest.raises(ValueError, match="total-pages"):
        C.EsReve().fetch_dynamic()


def test_403_no_cambia_de_clave(monkeypatch):
    class Forbidden(FakeClient):
        def get(self, url, params=None):
            self.calls.append(params["page"])
            return FakeResp([], 1, 403)
    cl = Forbidden([[]])
    monkeypatch.setenv("REVE_API_KEY_2", "k2")
    _patch(monkeypatch, cl)
    with pytest.raises(C.RateLimited):
        C.EsReve().fetch_dynamic()
    assert cl.calls == [1]  # un 403 puede ser un bloqueo: no se prueba otra clave y se enfria (RateLimited, status 429)


def test_static_incompleto_se_rechaza(monkeypatch):
    loc = {"id": "L1", "evses": [{"evse_id": "E1", "connectors": []}]}
    cl = FakeClient([[loc]])
    cl.total = 50
    _patch(monkeypatch, cl)
    with pytest.raises(ValueError, match="incompleto"):
        C.EsReve().fetch_static()


# --- auditoria 2026-12-19: estado nulo, 5xx puntuales y 403 ---
class SeqClient(FakeClient):
    """Respuestas en secuencia por llamada: lista de codigos HTTP o excepciones; despues, paginas normales."""
    def __init__(self, pages, seq):
        super().__init__(pages)
        self.seq = list(seq)

    def get(self, url, params=None):
        self.calls.append(params["page"])
        if self.seq:
            s = self.seq.pop(0)
            if isinstance(s, Exception):
                raise s
            return FakeResp([], 1, s)
        return FakeResp(self.pages[params["page"] - 1], len(self.pages), total=self.total)


def test_estado_nulo_o_texto_no_se_descarta_ni_se_confunde_con_retirado(monkeypatch):
    cl = FakeClient([[{"evse_id": "A", "operational_status": None}, {"evse_id": "B", "operational_status": "TRUE"},
                      {"evse_id": "C", "operational_status": "raro"}]])
    _patch(monkeypatch, cl)
    f = C.EsReve().fetch_dynamic()
    assert {k: v[:2] for k, v in f.data.items()} == {"A": (0, "null"), "B": (6, "true"), "C": (0, "raro")}  # UNKNOWN con el original conservado


def test_5xx_puntual_se_reintenta_una_vez_y_el_barrido_continua(monkeypatch):
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    cl = SeqClient([[{"evse_id": "A", "operational_status": True}]], [504])
    _patch(monkeypatch, cl)
    f = C.EsReve().fetch_dynamic()
    assert cl.calls == [1, 1] and list(f.data) == ["A"]          # misma pagina repetida; no se pierde el barrido


def test_5xx_repetido_agota_el_presupuesto_de_reintentos(monkeypatch):
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    cl = SeqClient([[{"evse_id": "A", "operational_status": True}]], [503, 504, 504])
    _patch(monkeypatch, cl)
    with pytest.raises(C.HttpStatusError):
        C.EsReve().fetch_dynamic()
    assert cl.calls == [1, 1, 1]                                 # RETRY_5XX=2 reintentos como maximo


def test_error_de_red_se_reintenta_y_403_se_trata_como_bloqueo_sin_cambiar_de_clave(monkeypatch):
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    cl = SeqClient([[{"evse_id": "A", "operational_status": True}]], [C.httpx.ReadTimeout("t")])
    _patch(monkeypatch, cl)
    assert list(C.EsReve().fetch_dynamic().data) == ["A"]
    monkeypatch.setenv("REVE_API_KEY_2", "k2")
    cl2 = SeqClient([[]], [403])
    _patch(monkeypatch, cl2)
    with pytest.raises(C.RateLimited):                           # status=429 -> run_layer activa el enfriamiento
        C.EsReve().fetch_dynamic()
    assert cl2.calls == [1]                                      # sin reintento ni clave de reserva


def test_el_429_sigue_sin_reintentarse(monkeypatch):
    monkeypatch.setattr(C.time, "sleep", lambda s: pytest.fail("no debe esperar/reintentar ante 429"))
    cl = SeqClient([[]], [429])
    _patch(monkeypatch, cl)
    with pytest.raises(C.RateLimited):
        C.EsReve().fetch_dynamic()
    assert cl.calls == [1]
