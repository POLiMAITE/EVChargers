"""Agregador del Reino Unido (feeds OCPI de operadores): sin red, con respuestas OCPI simuladas (forma real de char.gy)."""
import json

import httpx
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
    fr = {**F1, "auth": "token_raw", "env": "UK_TEST_RAW"}
    calls = _patch(monkeypatch, [fr], {fr["url"]: [[loc(1)]]})
    monkeypatch.setenv("UK_TEST_RAW", "clave_plana")
    U.UkOcpi().fetch_dynamic()
    assert calls[0][2]["Authorization"] == "Token clave_plana"  # Token sin base64 (Eco-Movement)
    fb = {**F1, "auth": "basic", "env": "UK_TEST_BASIC"}
    calls = _patch(monkeypatch, [fb], {fb["url"]: [[loc(1)]]})
    monkeypatch.setenv("UK_TEST_BASIC", "user:pass")
    U.UkOcpi().fetch_dynamic()
    assert calls[0][2]["Authorization"] == "Basic dXNlcjpwYXNz"


def test_tarifas_ocpi_se_descargan_desde_tariffs_url(monkeypatch):
    t_url = "https://a.test/tariffs"
    ft = {**F1, "tariffs_url": t_url}
    tariff = {"party_id": "IOY", "id": "GB*T1", "currency": "GBP",
              "elements": [{"restrictions": None, "price_components": [{"type": "ENERGY", "price": 0.519}]}]}
    _patch(monkeypatch, [ft], {t_url: [[tariff]]})
    rows = U.UkOcpi().fetch_tariffs().data
    assert len(rows) == 1 and rows[0]["tariff_id"] == "GB*T1" and rows[0]["currency"] == "GBP" and rows[0]["price_energy_kwh"] == 0.519


def test_feeds_yaml_valido_y_feeds_activos_configurados():
    feeds = U.load_feeds.__wrapped__() if hasattr(U.load_feeds, "__wrapped__") else __import__("yaml").safe_load(open(U.HERE / "feeds.yaml", encoding="utf-8"))["feeds"]
    ids = [f["id"] for f in feeds]
    assert len(ids) == len(set(ids)) and "chargy" in ids and "ecomovement" in ids and "gridserve" in ids and "shell" in ids and "ubitricity" in ids
    activos = [f["id"] for f in feeds if f.get("enabled")]
    assert activos == ["ecomovement", "gridserve", "shell"]  # char.gy da 403 a GitHub; ubitricity preparado (enabled: false)
    for f in feeds:
        assert f.get("auth") in ("none", "token", "token_raw", "bearer", "basic", "header")
        if f.get("auth") in ("token", "token_raw", "bearer", "basic", "header"):
            assert f["env"].startswith("UK_")  # las claves nunca van en el repositorio
        if f.get("auth") == "header":
            assert f.get("header")  # nombre de la cabecera obligatorio
    gs = next(f for f in feeds if f["id"] == "gridserve")
    assert gs["auth"] == "header" and gs["header"] == "ec-subscription-key" and gs["paginate"] is False and gs["tariffs_url"]
    sh = next(f for f in feeds if f["id"] == "shell")
    ub = next(f for f in feeds if f["id"] == "ubitricity")
    assert sh["auth"] == "bearer" and sh["env"] == "UK_SHELL_TOKEN" and sh["url"] and sh["tariffs_url"]
    assert ub["enabled"] is False and ub["auth"] == "bearer" and ub["env"] == "UK_UBITRICITY_TOKEN"
    assert ub["pause_s"] >= 3.0 and ub["retry_429"] >= 1


def test_registrado_pero_fuera_de_los_ciclos_por_defecto():
    from jobs.run import REGISTRY
    c = REGISTRY["uk_ocpi"]
    assert c.slow and c.confirm_missing and c.country == "GB"
    assert not c.cooldown_on_429  # el enfriamiento es por feed, no de toda la fuente (2026-12-19)


def test_auth_header_cabecera_personalizada(monkeypatch):
    fh = {**F1, "auth": "header", "header": "ec-subscription-key", "env": "UK_TEST_HDR"}
    calls = _patch(monkeypatch, [fh], {fh["url"]: [[loc(1)]]})
    with pytest.raises(RuntimeError, match="UK_TEST_HDR"):
        U.UkOcpi().fetch_dynamic()  # sin la variable no se hace ninguna peticion
    assert calls == []
    monkeypatch.setenv("UK_TEST_HDR", "clave123")
    fx = {**F1, "auth": "header", "env": "UK_TEST_HDR"}  # sin `header`
    with pytest.raises(ValueError, match="header"):
        U._headers(fx)
    U.UkOcpi().fetch_dynamic()
    assert calls[0][2]["ec-subscription-key"] == "clave123" and "Authorization" not in calls[0][2]


def _patch_root_list(monkeypatch, feed, items):
    monkeypatch.setattr(U, "PAUSE_S", 0)
    calls = []

    def fake_get(url, **kw):
        calls.append((url, kw.get("params"), kw.get("headers")))
        return HttpResult(json.dumps(items).encode(), 200, 7, {})  # lista JSON en raiz, sin X-Total-Count
    monkeypatch.setattr(U.http, "get", fake_get)
    return calls


def test_paginate_false_una_peticion_sin_offset_ni_limit_con_lista_en_raiz(monkeypatch):
    fg = {**F1, "paginate": False}  # limit=2 pero devuelve 5 ubicaciones
    calls = _patch_root_list(monkeypatch, fg, [loc(i) for i in range(1, 6)])
    items, _, _ = U.UkOcpi()._fetch_feed(fg)
    assert len(calls) == 1 and calls[0][1] is None and len(items) == 5


def test_antibucle_si_la_api_ignora_offset_y_limit_y_no_hay_total(monkeypatch):
    calls = _patch_root_list(monkeypatch, F1, [loc(1), loc(2)])  # paginate por defecto, limit=2: siempre los mismos IDs
    items, _, _ = U.UkOcpi()._fetch_feed(F1)
    assert len(calls) == 2  # la segunda pagina no aporta IDs nuevos: se corta (no MAX_PAGES)
    assert len({i["id"] for i in items}) == 2


def test_gridserve_out_of_order_con_guiones_bajos_mapea_a_estado_3(monkeypatch):
    _patch(monkeypatch, [F1], {F1["url"]: [[loc(1, "OUT_OF_ORDER")]]})
    assert U.UkOcpi().fetch_dynamic().data["GB*CGY*E*00001"] == (3, "OUT_OF_ORDER")


def test_auth_bearer_desde_variable_de_entorno(monkeypatch):
    fb = {**F1, "auth": "bearer", "env": "UK_TEST_BEARER"}
    calls = _patch(monkeypatch, [fb], {fb["url"]: [[loc(1)]]})
    with pytest.raises(RuntimeError, match="UK_TEST_BEARER"):
        U.UkOcpi().fetch_dynamic()
    assert calls == []
    monkeypatch.setenv("UK_TEST_BEARER", "tok_bearer_123")
    U.UkOcpi().fetch_dynamic()
    assert calls[0][2]["Authorization"] == "Bearer tok_bearer_123"


def test_http_429_de_httpx_se_envuelve_en_ratelimited(monkeypatch):
    monkeypatch.setattr(U, "PAUSE_S", 0)

    def fake_get(*a, **kw):
        req = httpx.Request("GET", "https://open-chargepoints.test/locations")
        resp = httpx.Response(429, request=req)
        raise httpx.HTTPStatusError("HTTP 429", request=req, response=resp)

    monkeypatch.setattr(U.http, "get", fake_get)
    with pytest.raises(U.RateLimited) as e:
        U.UkOcpi()._fetch_feed(F1)
    assert e.value.status == 429 and e.value.__cause__ is None


def test_retry_429_en_feed_respeta_retry_after_y_agota_reintentos(monkeypatch):
    monkeypatch.setattr(U, "PAUSE_S", 0)
    sleeps = []
    monkeypatch.setattr(U.time, "sleep", lambda s: sleeps.append(s))

    calls = [0]

    def fake_ok_after_retry(*a, **kw):
        calls[0] += 1
        req = httpx.Request("GET", "https://open-chargepoints.test/locations")
        if calls[0] == 1:
            resp = httpx.Response(429, request=req, headers={"retry-after": "5"})
            raise httpx.HTTPStatusError("HTTP 429", request=req, response=resp)
        return HttpResult(json.dumps({"data": [loc(1)], "status_code": 1000}).encode(), 200, 7, {"X-Total-Count": "1"})

    monkeypatch.setattr(U.http, "get", fake_ok_after_retry)
    items, _, _ = U.UkOcpi()._fetch_feed({**F1, "retry_429": 2})
    assert sleeps == [5] and len(items) == 1

    sleeps.clear()

    def fake_always_429(*a, **kw):
        req = httpx.Request("GET", "https://open-chargepoints.test/locations")
        resp = httpx.Response(429, request=req)
        raise httpx.HTTPStatusError("HTTP 429", request=req, response=resp)

    monkeypatch.setattr(U.http, "get", fake_always_429)
    with pytest.raises(U.RateLimited) as e:
        U.UkOcpi()._fetch_feed({**F1, "retry_429": 1})
    assert sleeps == [20] and e.value.status == 429 and e.value.__cause__ is None


def test_presupuesto_por_capa_en_uk_y_global_por_fuente_en_reve(tmp_path):
    """2026-12-19: las tarifas diarias de UK se perdian (RateLimitExceeded 4/4) porque dinamico/estatico/tarifas compartian contador."""
    import pytest
    from connectors.es_reve.connector import EsReve
    from core import http as H
    from core.storage import LocalStorage
    assert U.UkOcpi.budget_per_layer is True and EsReve.budget_per_layer is False  # REVE conserva su contador global (cuota oficial)
    st = LocalStorage(str(tmp_path))
    for _ in range(4):
        H.check_budget(st, "uk_ocpi", 4, "dynamic")
    with pytest.raises(H.RateLimitExceeded):
        H.check_budget(st, "uk_ocpi", 4, "dynamic")
    H.check_budget(st, "uk_ocpi", 4, "static")    # otra capa: no compite
    H.check_budget(st, "uk_ocpi", 4, "tariffs")
    H.check_budget(st, "es_reve", 3)              # sin capa: clave historica state/ratelimit_<fuente>.json
    assert st.get("state/ratelimit_es_reve.json") is not None


def test_run_layer_usa_el_presupuesto_por_capa_solo_si_el_conector_lo_pide(tmp_path):
    from connectors.base import Connector, Fetched
    from core.storage import LocalStorage
    from jobs.run import run_layer

    class C(Connector):
        name, country, layers, max_requests_per_hour = "x_test", "NL", ("dynamic",), 1
        budget_per_layer = True
        def fetch_dynamic(self): return Fetched({"a": (1, "AVAILABLE")})

    st = LocalStorage(str(tmp_path))
    assert run_layer(st, C(), "dynamic") is True
    assert st.get("state/ratelimit_x_test_dynamic.json") is not None and st.get("state/ratelimit_x_test.json") is None
    C.budget_per_layer = False
    assert run_layer(st, C(), "dynamic") is True
    assert st.get("state/ratelimit_x_test.json") is not None


# --- aislamiento por feed (2026-12-19) ---
F2 = {**F1, "id": "b", "url": "https://b.test/locations"}


def _patch_feeds(monkeypatch, pages, down=None, code=429):
    """pages: url -> lista de paginas. down: urls que devuelven `code`."""
    monkeypatch.setattr(U, "PAUSE_S", 0)
    monkeypatch.setattr(U, "load_feeds", lambda: [F1, F2])
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        if url in (down or ()):
            raise http.HttpStatusError(code, url)
        n = kw["params"]["offset"] // kw["params"]["limit"]
        page = pages[url][n] if n < len(pages[url]) else []
        return HttpResult(json.dumps({"data": page, "status_code": 1000}).encode(), 200, 7, {"X-Total-Count": str(sum(len(p) for p in pages[url]))})
    monkeypatch.setattr(U.http, "get", fake_get)
    return calls


def _conn(storage):
    c = U.UkOcpi()
    c.storage = storage
    return c


def test_un_feed_caido_no_tumba_a_los_demas_y_hereda_su_estado_sin_tombstones(monkeypatch, tmp_path):
    from core import cdc
    from core.storage import LocalStorage
    st = LocalStorage(str(tmp_path))
    pages = {F1["url"]: [[loc(1, "AVAILABLE")]], F2["url"]: [[loc(2, "CHARGING", party="SHL")]]}
    _patch_feeds(monkeypatch, pages)
    c = _conn(st)
    first = c.fetch_dynamic()
    assert sorted(first.data) == ["GB*CGY*E*00001", "GB*CGY*E*00002"] and not first.notes
    cdc.write_cycle(st, "uk_ocpi", "GB", first.data, "r1")  # estado de partida en el almacen
    # el feed B cae (429): A responde
    _patch_feeds(monkeypatch, pages, down={F2["url"]})
    f = _conn(st).fetch_dynamic()
    assert f.data["GB*CGY*E*00002"] == (5, "CHARGING")            # heredado del ultimo estado conocido
    assert "b (RateLimited" in f.notes["warning"] and "1 EVSE" in f.notes["warning"]
    assert cdc.diff(cdc.load_state(st, cdc.part_prefix("uk_ocpi", "GB", __import__("datetime").datetime.now(__import__("datetime").timezone.utc))), f.data) == []  # ningun tombstone
    assert st.get("state/cooldown_uk_ocpi_b.json") is not None and st.get("state/cooldown_uk_ocpi_a.json") is None


def test_feed_en_enfriamiento_se_salta_sin_hacer_peticiones(monkeypatch, tmp_path):
    from core.storage import LocalStorage
    st = LocalStorage(str(tmp_path))
    pages = {F1["url"]: [[loc(1)]], F2["url"]: [[loc(2, party="SHL")]]}
    _patch_feeds(monkeypatch, pages)
    _conn(st).fetch_dynamic()                                     # escribe el mapa de propietarios
    _patch_feeds(monkeypatch, pages, down={F2["url"]})
    _conn(st).fetch_dynamic()                                     # B da 429 -> enfriamiento
    calls = _patch_feeds(monkeypatch, pages)
    f = _conn(st).fetch_dynamic()
    assert F2["url"] not in calls and "en espera hasta" in f.notes["warning"]


def test_si_fallan_todos_los_feeds_falla_con_la_causa_original(monkeypatch, tmp_path):
    from core.storage import LocalStorage
    _patch_feeds(monkeypatch, {F1["url"]: [[loc(1)]], F2["url"]: [[loc(2)]]}, down={F1["url"], F2["url"]})
    with pytest.raises(U.RateLimited):
        _conn(LocalStorage(str(tmp_path))).fetch_dynamic()


def test_sin_mapa_de_propietarios_no_se_hereda_a_ciegas(monkeypatch, tmp_path):
    from core.storage import LocalStorage
    _patch_feeds(monkeypatch, {F1["url"]: [[loc(1)]], F2["url"]: [[loc(2)]]}, down={F2["url"]})
    with pytest.raises(RuntimeError, match="uk_owner"):
        _conn(LocalStorage(str(tmp_path))).fetch_dynamic()


def test_estatico_y_tarifas_no_escriben_catalogo_parcial(monkeypatch, tmp_path):
    from core.storage import LocalStorage
    _patch_feeds(monkeypatch, {F1["url"]: [[loc(1)]], F2["url"]: [[loc(2)]]}, down={F2["url"]})
    with pytest.raises(RuntimeError, match="incompleta"):
        _conn(LocalStorage(str(tmp_path))).fetch_static()


def test_run_layer_deja_ok_con_aviso_cuando_hay_exito_parcial(monkeypatch, tmp_path):
    from core.storage import LocalStorage
    from jobs.run import run_layer
    st = LocalStorage(str(tmp_path))
    pages = {F1["url"]: [[loc(1)]], F2["url"]: [[loc(2, party="SHL")]]}
    c = U.UkOcpi()
    _patch_feeds(monkeypatch, pages)
    assert run_layer(st, c, "dynamic") is True
    _patch_feeds(monkeypatch, pages, down={F2["url"]})
    assert run_layer(st, c, "dynamic") is True                    # exito parcial: no pone el workflow en rojo


# --- caducidad del estado heredado y catalogo por operador (2026-12-29: Shell estuvo congelado seis dias sin aviso) ---
def _tarifa(tid, party="CGY", price=0.5):
    return {"party_id": party, "id": tid, "currency": "GBP", "elements": [{"price_components": [{"type": "ENERGY", "price": price}]}]}


def test_el_estado_heredado_caduca_y_vuelve_al_recuperarse_el_operador(monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    from core import cdc
    from core.storage import LocalStorage
    st = LocalStorage(str(tmp_path))
    pages = {F1["url"]: [[loc(1, "AVAILABLE")]], F2["url"]: [[loc(2, "CHARGING", party="SHL")]]}
    t0 = datetime(2026, 12, 23, 8, 0, tzinfo=timezone.utc)

    def ciclo(h, down=None):
        t = t0 + timedelta(hours=h)
        _patch_feeds(monkeypatch, pages, down=down, code=500)  # 500: sin enfriamiento, para no depender del reloj real
        f = _conn(st).fetch_dynamic(t)
        cdc.write_cycle(st, "uk_ocpi", "GB", f.data, f"r{h}", t, confirm_missing=True)
        return f
    ciclo(0)
    assert ciclo(2, {F2["url"]}).data["GB*CGY*E*00002"] == (5, "CHARGING")          # corte breve: se conserva
    f = ciclo(4, {F2["url"]})
    assert f.data["GB*CGY*E*00002"] == (0, cdc.STALE_RAW) and "1 sin dato" in f.notes["warning"]  # caducado: desconocido, no «cargando»
    assert f.data["GB*CGY*E*00001"] == (1, "AVAILABLE")                             # el operador sano no se ve afectado
    assert ciclo(30, {F2["url"]}).data["GB*CGY*E*00002"] == (0, cdc.STALE_RAW)      # sigue asi al cambiar de dia
    f = ciclo(31)
    assert f.data["GB*CGY*E*00002"] == (5, "CHARGING") and not f.notes              # al volver, dato real


def test_sin_constancia_del_ultimo_exito_no_se_hereda(monkeypatch, tmp_path):
    """Primera ejecucion tras instalar la caducidad, con un operador que ya estaba caido: no consta desde cuando, asi que es UNKNOWN."""
    from core import cdc
    from core.storage import LocalStorage
    st = LocalStorage(str(tmp_path))
    pages = {F1["url"]: [[loc(1)]], F2["url"]: [[loc(2, "CHARGING", party="SHL")]]}
    _patch_feeds(monkeypatch, pages)
    cdc.write_cycle(st, "uk_ocpi", "GB", _conn(st).fetch_dynamic().data, "r1")
    st.delete(U.FEEDS_KEY)
    _patch_feeds(monkeypatch, pages, down={F2["url"]})
    assert _conn(st).fetch_dynamic().data["GB*CGY*E*00002"] == (0, cdc.STALE_RAW)


def test_un_operador_caido_no_bloquea_catalogo_ni_tarifas_de_los_demas(monkeypatch, tmp_path):
    from core import schemas as S
    from core.storage import LocalStorage
    from jobs.run import run_layer
    st = LocalStorage(str(tmp_path))
    f1, f2 = {**F1, "tariffs_url": "https://a.test/tariffs"}, {**F2, "tariffs_url": "https://b.test/tariffs"}
    pages = {f1["url"]: [[loc(1)]], f2["url"]: [[loc(2, party="SHL")]], f1["tariffs_url"]: [[_tarifa("T1")]], f2["tariffs_url"]: [[_tarifa("T2", "SHL")]]}

    def leer(layer, key):
        k = max(x for x in st.list(f"{layer}/source=uk_ocpi/") if x.endswith(f"/{layer}.parquet"))
        return {r[key]: r for r in S.read_parquet_bytes(st.get(k))}

    def fila(down=None):
        _patch_feeds(monkeypatch, pages, down=down, code=500)
        monkeypatch.setattr(U, "load_feeds", lambda: [f1, f2])
        c = U.UkOcpi()
        return [run_layer(st, c, layer) for layer in ("dynamic", "static", "tariffs")]
    assert fila() == [True] * 3
    pages[f1["url"]] = [[loc(1), loc(3)]]                                    # el operador sano anade un punto y cambia un precio
    pages[f1["tariffs_url"]] = [[_tarifa("T1", price=0.7)]]
    assert fila({f2["url"], f2["tariffs_url"]}) == [True] * 3
    assert sorted(leer("static", "evse_id")) == [f"GB*CGY*E*0000{i}" for i in (1, 2, 3)]
    t = leer("tariffs", "tariff_id")
    assert t["T1"]["price_energy_kwh"] == 0.7 and t["T2"]["price_energy_kwh"] == 0.5
    pages[f1["tariffs_url"]] = [[_tarifa("T1", price=0.8)]]
    assert fila({f2["url"], f2["tariffs_url"]})[2] is True and set(leer("tariffs", "tariff_id")) == {"T1", "T2"}  # y se mantiene al dia siguiente


def test_cuenta_compartida_solo_conserva_los_operadores_indicados(monkeypatch):
    """La cuenta de Shell devuelve tambien Ubitricity desde el 2026-12-23: filtrar no debe parecer un barrido incompleto."""
    a, b = loc(1), loc(2)
    a["operator"], b["operator"] = {"name": "Shell Recharge"}, {"name": "Ubitricity"}
    fs = {**F1, "operators": ["Shell Recharge"]}
    _patch(monkeypatch, [fs], {fs["url"]: [[a, b]]})
    assert list(U.UkOcpi().fetch_dynamic().data) == ["GB*CGY*E*00001"]
    _patch(monkeypatch, [{**fs, "operators": ["Otro nombre"]}], {fs["url"]: [[a, b]]})
    with pytest.raises(ValueError, match="ninguna de las 2 ubicaciones"):  # no se dan por retirados todos sus puntos
        U.UkOcpi().fetch_dynamic()


def test_el_feed_de_shell_cabe_en_el_limite_por_minuto():
    sh = next(f for f in __import__("yaml").safe_load(open(U.HERE / "feeds.yaml", encoding="utf-8"))["feeds"] if f["id"] == "shell")
    assert sh["operators"] == ["Shell Recharge"] and sh["limit"] == 1000 and sh["pause_s"] >= 3.0  # 13 paginas a menos de 20 por minuto
