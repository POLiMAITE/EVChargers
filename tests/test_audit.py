"""Regresiones de la auditoria 2026-12-04."""
from datetime import datetime, timedelta, timezone

import pytest

from core import cdc, schemas as S
from core.clean import clean_static
from core.storage import LocalStorage
from connectors.ocpi_common import connector_kw

T = lambda h, m=0: datetime(2026, 12, 4, h, m, tzinfo=timezone.utc)


def test_evse_that_disappears_gets_tombstone_and_leaves_state(tmp_path):
    st = LocalStorage(str(tmp_path))
    cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING"), "b": (5, "CHARGING"), "c": (1, "AVAILABLE")}, "r1", T(0))
    cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING"), "c": (1, "AVAILABLE")}, "r2", T(0, 15))  # b desaparece
    prefix = cdc.part_prefix("x", "NL", T(0))
    assert "b" not in cdc.load_state(st, prefix)
    cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING"), "b": (1, "AVAILABLE"), "c": (1, "AVAILABLE")}, "r3", T(0, 30))
    assert cdc.load_state(st, prefix)["b"] == (1, "AVAILABLE")  # reaparece como nuevo


def test_raw_change_with_same_status_is_recorded(tmp_path):
    st = LocalStorage(str(tmp_path))
    cdc.write_cycle(st, "x", "NL", {"a": (0, "UNKNOWN")}, "r1", T(0))
    assert cdc.write_cycle(st, "x", "NL", {"a": (0, "REMOVED")}, "r2", T(0, 15)) == 1
    assert cdc.load_state(st, cdc.part_prefix("x", "NL", T(0)))["a"] == (0, "REMOVED")


def test_partial_feed_is_rejected(tmp_path):
    st = LocalStorage(str(tmp_path))
    full = {str(i): (1, "AVAILABLE") for i in range(100)}
    cdc.write_cycle(st, "x", "NL", full, "r1", T(0))
    with pytest.raises(cdc.PartialFeedError):
        cdc.write_cycle(st, "x", "NL", {str(i): (1, "AVAILABLE") for i in range(10)}, "r2", T(0, 15))


def test_compaction_rerun_keeps_runs(tmp_path):
    from jobs.compact import compact_day
    from core.runlog import log_run
    st = LocalStorage(str(tmp_path))
    mk = lambda i, s: dict(run_id=f"r{i}", ts_utc=T(1, i), source=s, layer="dynamic", ok=True)
    for i in range(3): log_run(st, mk(i, "x"))
    compact_day(st, T(0), sources=["x"])
    for i in range(3, 5): log_run(st, mk(i, "x"))          # ficheros tardios
    compact_day(st, T(0), sources=["x"])
    import pyarrow.parquet as pq, io
    t = pq.read_table(io.BytesIO(st.get("meta/ingestion_runs/date=2026-12-04/runs.parquet")))
    assert t.num_rows == 5


def test_hash_independent_of_row_order():
    from jobs.run import _hash_rows
    rows = [dict(evse_id="a", lat=1.0), dict(evse_id="b", lat=2.0)]
    assert _hash_rows(rows, "static") == _hash_rows(list(reversed(rows)), "static")


def test_clean_static_dedup_and_power_sanity():
    rows = [dict(evse_id="a", max_power_kw=22.0, lat=40, lon=3), dict(evse_id="a", max_power_kw=50.0, lat=40, lon=3),
            dict(evse_id="b", max_power_kw=160000.0, lat=40, lon=3), dict(evse_id="c", max_power_kw=7.0, lat=999, lon=3)]
    out, dups, bad = clean_static(rows)
    assert [r["evse_id"] for r in out] == ["a", "b", "c"] and dups == 1 and bad == 2
    assert out[1]["max_power_kw"] is None and out[2]["lat"] is None


def test_connector_kw_fallback():
    assert connector_kw({"max_electric_power": 11040}) == 11.04
    assert round(connector_kw({"max_voltage": 230, "max_amperage": 16, "power_type": "AC_3_PHASE"}), 2) == 11.04
    assert connector_kw({}) is None


def test_status_map_is_cached():
    from connectors.nl_ndw.connector import NlNdw
    c = NlNdw()
    assert c.status_map() is c.status_map()


def test_clean_static_nulls_coords_outside_country():
    rows = [dict(evse_id="a", country="NL", lat=39.67, lon=-95.67, max_power_kw=22),
            dict(evse_id="b", country="NL", lat=52.1, lon=5.1, max_power_kw=22),
            dict(evse_id="c", country="NL", lat=0.0, lon=0.0, max_power_kw=22),
            dict(evse_id="d", country="FR", lat=-20.9, lon=55.5, max_power_kw=22)]
    out, _, bad = clean_static(rows)
    assert (out[0]["lat"], out[1]["lat"], out[2]["lat"], out[3]["lat"]) == (None, 52.1, None, None)  # Reunion (FR) tambien queda fuera: no es Europa
    assert bad == 3


def test_intraday_merge_bounds_event_files_and_keeps_state(tmp_path):
    st = LocalStorage(str(tmp_path))
    cur = {"a": (1, "AVAILABLE"), "b": (1, "AVAILABLE")}
    cdc.write_cycle(st, "x", "NL", dict(cur), "r0", T(0))
    for i in range(1, 30):
        cur = {"a": (1 + i % 2, "S%d" % (i % 2)), "b": (1, "AVAILABLE")}
        if i == 15:
            cur.pop("b")  # tombstone en mitad del dia
        cdc.write_cycle(st, "x", "NL", dict(cur), "r%d" % i, T(i // 4, (i % 4) * 15))
    prefix = cdc.part_prefix("x", "NL", T(0))
    n_events = [k for k in st.list(prefix) if "events" in k]
    assert len(n_events) <= cdc.MERGE_AT
    assert cdc.load_state(st, prefix) == cur


def test_parquet_convierte_numeros_a_texto():
    import pyarrow as pa
    from core import schemas as S
    rows = [{"x": 8001, "y": "a"}, {"x": None, "y": "b"}]
    out = S.read_parquet_bytes(S.to_parquet_bytes(rows, pa.schema([("x", pa.string()), ("y", pa.string())])))
    assert out[0]["x"] == "8001" and out[1]["x"] is None


def test_cdc_src_ts_no_provoca_eventos_y_se_guarda(tmp_path):
    st = LocalStorage(str(tmp_path))
    ts1 = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)
    ts2 = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    cdc.write_cycle(st, "x", "ES", {"a": (6, "true", ts1)}, "r1", T(0))
    # mismo (status, raw) con otro src_ts: NO es un cambio
    assert cdc.write_cycle(st, "x", "ES", {"a": (6, "true", ts2)}, "r2", T(0, 15)) == 0
    assert cdc.write_cycle(st, "x", "ES", {"a": (3, "false", ts2)}, "r3", T(0, 30)) == 1
    rows = []
    for k in st.list(cdc.part_prefix("x", "ES", T(0))):
        rows += S.read_parquet_bytes(st.get(k))
    assert {r["src_ts_utc"] for r in rows if r["status"] == 3} == {ts2}
    assert cdc.load_state(st, cdc.part_prefix("x", "ES", T(0)))["a"] == (3, "false")


def test_compatibilidad_con_ficheros_antiguos_sin_src_ts(tmp_path):
    """Datos ya guardados (sin columna src_ts_utc) conviven con los nuevos: ciclo, fusion intradia y compactacion."""
    import io
    import pyarrow as pa
    import pyarrow.parquet as pq
    from jobs.compact import compact_day
    st = LocalStorage(str(tmp_path))
    old = pa.schema([("evse_id", pa.string()), ("ts_utc", pa.timestamp("s", tz="UTC")), ("status", pa.int8()),
                     ("status_raw", pa.string()), ("run_id", pa.string())])
    prefix = cdc.part_prefix("x", "NL", T(0))
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pylist([dict(evse_id="a", ts_utc=T(0), status=1, status_raw="A", run_id="r0")], schema=old), buf)
    st.put(prefix + "keyframe.parquet", buf.getvalue())
    for i in range(1, 12):  # cruza MERGE_AT: fusion de eventos antiguos y nuevos
        cdc.write_cycle(st, "x", "NL", {"a": (1 + i % 2, "S%d" % i)}, "r%d" % i, T(0, i))
    assert cdc.load_state(st, prefix)["a"] == (2, "S11")
    assert compact_day(st, T(0), sources=["x"]) > 0
    rows = [r for k in st.list(prefix) if k.endswith("events.parquet") for r in S.read_parquet_bytes(st.get(k))]
    assert len(rows) >= 11 and "src_ts_utc" in rows[0]


def test_patron_semanal_espana_usa_fuera_de_servicio(tmp_path):
    from jobs import build_site as B
    st = LocalStorage(str(tmp_path))
    rows = [dict(source="es_reve", date="2026-12-01", hour=h, n=100, charging=0, available=0, occupied=0,
                 out_of_order=10, unknown=0, operational=90) for h in range(24)]
    from jobs.profiles import PROFILE
    st.put("meta/daily_profile/source=es_reve/date=2026-12-01/profile.parquet", S.to_parquet_bytes(rows, PROFILE))
    w = B._weekly(st)["es_reve"]
    assert w["metric"] == "out_of_order" and w["grid"][1][5] == 10.0  # 2026-12-01 es martes (indice 1)


def test_if_missing_omite_fuentes_con_capturas(tmp_path, monkeypatch, capsys):
    from jobs import run as R
    st = LocalStorage(str(tmp_path))
    st.put("static/source=de_mobidata/capture_date=2026-12-01/static.parquet", b"x")
    calls = []
    monkeypatch.setattr(R, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(R, "get_storage", lambda: st)
    monkeypatch.setattr(R, "run_layer", lambda storage, conn, layer: calls.append(conn.name) or True)
    assert R.main(["static", "--sources", "de_mobidata,es_reve", "--if-missing"]) == 0
    assert calls == ["es_reve"] and "se omite" in capsys.readouterr().out


def test_429_activa_enfriamiento_y_bloquea_ejecuciones_siguientes(tmp_path):
    from datetime import timedelta
    from jobs import run as R
    from connectors.base import Connector
    from connectors.es_reve.connector import RateLimited

    class Quemado(Connector):
        name, country, layers = "x429", "ES", ("dynamic",)
        cooldown_on_429 = True
        calls = 0
        def fetch_dynamic(self):
            Quemado.calls += 1
            raise RateLimited("429")

    st = LocalStorage(str(tmp_path))
    assert R.run_layer(st, Quemado(), "dynamic") is False and Quemado.calls == 1
    assert R.run_layer(st, Quemado(), "dynamic") is False and Quemado.calls == 1  # bloqueado: no llama a la API
    # cuando pasa la hora de espera, vuelve a intentarlo
    now = datetime.now(timezone.utc)
    R.set_cooldown(st, "x429", now - timedelta(hours=3))
    assert R.run_layer(st, Quemado(), "dynamic") is False and Quemado.calls == 2


def test_presupuesto_de_ejecuciones_por_hora_de_reve():
    from connectors.es_reve.connector import EsReve
    assert EsReve.max_requests_per_hour == 3


def test_keyframe_parcial_frente_a_ayer_se_rechaza(tmp_path):
    st = LocalStorage(str(tmp_path))
    full = {str(i): (1, "AVAILABLE") for i in range(10)}
    cdc.write_cycle(st, "x", "NL", full, "r1", datetime(2026, 12, 3, 5, 0, tzinfo=timezone.utc))
    with pytest.raises(cdc.PartialFeedError):  # primer ciclo del dia siguiente con 2 de 10 EVSE
        cdc.write_cycle(st, "x", "NL", {"0": (1, "AVAILABLE"), "1": (1, "AVAILABLE")}, "r2",
                        datetime(2026, 12, 4, 0, 2, tzinfo=timezone.utc))
    assert cdc.write_cycle(st, "x", "NL", full, "r3", datetime(2026, 12, 4, 0, 17, tzinfo=timezone.utc)) == 10  # el completo si


def test_compactacion_recupera_dias_saltados(tmp_path):
    from jobs.compact import compact_previous_day
    st = LocalStorage(str(tmp_path))
    now = datetime.now(timezone.utc)
    for back in (2, 3):  # dos dias atras y tres dias atras con ficheros sin compactar
        d = now - timedelta(days=back)
        cdc.write_cycle(st, "x", "NL", {"a": (1, "A")}, "k", d.replace(hour=0, minute=1))
        cdc.write_cycle(st, "x", "NL", {"a": (2, "B")}, "e1", d.replace(hour=1))
        cdc.write_cycle(st, "x", "NL", {"a": (1, "C")}, "e2", d.replace(hour=2))
    import jobs.run as R
    monkey_sources = ["x"]
    from jobs import compact as K
    orig = K.compact_day
    K.compact_day = lambda storage, day, sources=None, listings=None: orig(storage, day, sources=monkey_sources)
    try:
        compact_previous_day(st)
    finally:
        K.compact_day = orig
    for back in (2, 3):
        pfx = cdc.part_prefix("x", "NL", now - timedelta(days=back))
        assert [k.rsplit("/", 1)[-1] for k in st.list(pfx)] == ["events.parquet", "keyframe.parquet"]


def test_perfil_horario_omite_horas_sin_captura_reciente(tmp_path):
    from jobs import profiles as P
    from core.runlog import log_run
    st = LocalStorage(str(tmp_path))
    day = datetime(2026, 12, 4, tzinfo=timezone.utc)
    cdc.write_cycle(st, "nl_ndw", "NL", {"a": (5, "CHARGING")}, "k", T(0, 5))
    for h in (1, 2, 8, 9):  # capturas correctas en 01, 02, 08 y 09; hueco de 02:00 a 08:00
        log_run(st, dict(run_id="r%d" % h, ts_utc=T(h, 1), source="nl_ndw", layer="dynamic", ok=True))
    P.profile_day(st, "nl_ndw", day)
    rows = S.read_parquet_bytes(st.get("meta/daily_profile/source=nl_ndw/date=2026-12-04/profile.parquet"))
    hours = sorted(r["hour"] for r in rows)
    assert hours == [2, 3, 9, 10]  # cada hora necesita una captura ok en los 90 min ANTERIORES; la de 01:01 no cubre las 01:00; 04-08 y 11+ quedan vacias


def test_alemania_reintenta_5xx_y_errores_de_red_pero_no_indefinidamente(monkeypatch):
    import httpx
    from connectors.de_mobidata import connector as D
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    req = httpx.Request("GET", "http://x")

    def resp(code, headers=None):
        return httpx.Response(code, request=req, headers=headers or {})

    secuencia = [httpx.ConnectError("corte"), resp(502), resp(429, {"retry-after": "7"}), "OK"]
    esperas = []
    monkeypatch.setattr(D.time, "sleep", lambda s: esperas.append(s))

    def fake_get(*a, **k):
        x = secuencia.pop(0)
        if isinstance(x, Exception):
            raise x
        if x == "OK":
            return "RESULT"
        raise httpx.HTTPStatusError("e", request=req, response=x)
    monkeypatch.setattr(D.http, "get", fake_get)
    assert D.DeMobidata()._page("uid", 0) == "RESULT"
    assert 7 in esperas  # respeta Retry-After

    secuencia[:] = [httpx.ConnectError("x")] * 10
    with pytest.raises(httpx.ConnectError):
        D.DeMobidata()._page("uid", 0)
    assert len(secuencia) == 10 - (D.RETRY_TRANSIENT + 1)  # 1 intento + RETRY_TRANSIENT reintentos, no mas


def test_force_keyframe_acepta_un_recuento_que_baja_de_verdad(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path))
    full = {str(i): (1, "AVAILABLE") for i in range(10)}
    cdc.write_cycle(st, "x", "NL", full, "r1", datetime(2026, 12, 3, 5, 0, tzinfo=timezone.utc))
    few = {"0": (1, "AVAILABLE")}
    with pytest.raises(cdc.PartialFeedError, match="FORCE_KEYFRAME"):
        cdc.write_cycle(st, "x", "NL", few, "r2", datetime(2026, 12, 4, 0, 2, tzinfo=timezone.utc))
    monkeypatch.setenv("FORCE_KEYFRAME", "1")
    assert cdc.write_cycle(st, "x", "NL", few, "r3", datetime(2026, 12, 4, 0, 17, tzinfo=timezone.utc)) == 1


def test_fichero_borrado_por_la_compactacion_no_rompe_el_ciclo(tmp_path):
    st = LocalStorage(str(tmp_path))
    cdc.write_cycle(st, "x", "NL", {"a": (1, "A")}, "r1", T(0, 1))
    cdc.write_cycle(st, "x", "NL", {"a": (2, "B")}, "r2", T(1))
    prefix = cdc.part_prefix("x", "NL", T(0))
    real_get = st.get
    fantasma = prefix + "events_999999.parquet"
    real_list = st.list
    st.list = lambda p: real_list(p) + ([fantasma] if p == prefix else [])  # se lista un fichero que ya no existe
    st.get = lambda k: None if k == fantasma else real_get(k)
    assert cdc.load_state(st, prefix)["a"] == (2, "B")


def test_solo_las_fuentes_con_cuota_estricta_activan_el_enfriamiento():
    from jobs.run import REGISTRY
    assert {n for n, c in REGISTRY.items() if c.cooldown_on_429} == {"es_reve", "kr_ev", "pl_eipa"}  # uk_ocpi: enfriamiento POR FEED (propio del conector), no de toda la fuente


def test_tombstone_solo_si_falta_en_dos_barridos_seguidos(tmp_path):
    st = LocalStorage(str(tmp_path))
    full = {"a": (1, "x"), "b": (1, "x"), "c": (1, "x")}
    prefix = cdc.part_prefix("p", "ES", T(0))
    cdc.write_cycle(st, "p", "ES", full, "r0", T(0, 1), confirm_missing=True)
    sin_b = {"a": (1, "x"), "c": (1, "x")}
    assert cdc.write_cycle(st, "p", "ES", sin_b, "r1", T(1), confirm_missing=True) == 0  # 1.er barrido sin b: pagina desplazada?
    assert cdc.load_state(st, prefix)["b"] == (1, "x")
    assert cdc.write_cycle(st, "p", "ES", full, "r2", T(2), confirm_missing=True) == 0  # b reaparece: sin evento ni hueco
    assert cdc.write_cycle(st, "p", "ES", sin_b, "r3", T(3), confirm_missing=True) == 0
    assert cdc.write_cycle(st, "p", "ES", sin_b, "r4", T(4), confirm_missing=True) == 1  # 2.o barrido seguido: ahora si
    assert "b" not in cdc.load_state(st, prefix)
    assert cdc.write_cycle(st, "p", "ES", {"a": (1, "x"), "b": (1, "x"), "c": (1, "x")}, "r5", T(5), confirm_missing=True) == 1  # vuelve como nuevo


def test_force_keyframe_tambien_acepta_una_caida_intradia(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path))
    cdc.write_cycle(st, "x", "NL", {str(i): (1, "A") for i in range(10)}, "r1", T(0, 1))
    with pytest.raises(cdc.PartialFeedError, match="FORCE_KEYFRAME"):
        cdc.write_cycle(st, "x", "NL", {"0": (1, "A")}, "r2", T(1))
    monkeypatch.setenv("FORCE_KEYFRAME", "1")
    assert cdc.write_cycle(st, "x", "NL", {"0": (1, "A")}, "r3", T(2)) == 9  # 9 tombstones: la fuente cayo de verdad


def test_solo_las_fuentes_paginadas_confirman_desapariciones():
    from jobs.run import REGISTRY
    assert {n for n, c in REGISTRY.items() if c.confirm_missing} == {"es_reve", "de_mobidata", "kr_ev", "uk_ocpi"}


def test_perfil_horario_guarda_la_edad_y_el_patron_semanal_descarta_las_antiguas(tmp_path):
    from jobs import profiles as P, build_site as B
    st = LocalStorage(str(tmp_path))
    rows = [dict(source="nl_ndw", date="2026-12-01", hour=h, n=100, charging=50 if h == 5 else 10, available=0, occupied=0,
                 out_of_order=0, unknown=0, operational=0, age_min=400 if h == 5 else 10) for h in (5, 6)]
    st.put("meta/daily_profile/source=nl_ndw/date=2026-12-01/profile.parquet", S.to_parquet_bytes(rows, P.PROFILE))
    g = B._weekly(st)["nl_ndw"]["grid"][1]  # 2026-12-01 es martes
    assert g[6] is None and g[7] == 10.0  # (hora local = UTC+1) la hora 5 UTC hereda una captura de hace 400 min: no se promedia


def test_compactacion_con_src_ts_mezclado(tmp_path):
    from jobs.compact import compact_day
    st = LocalStorage(str(tmp_path))
    d = T(0)
    cdc.write_cycle(st, "x", "ES", {"a": (6, "true", T(0, 1))}, "k", T(0, 1))
    for h in range(1, 10):  # fusion intradia + compactacion con y sin src_ts
        cdc.write_cycle(st, "x", "ES", {"a": (3 if h % 2 else 6, str(h), T(h) if h % 3 else None)}, "e%d" % h, T(h))
    assert compact_day(st, d, sources=["x"]) > 0
    ev = S.read_parquet_bytes(st.get(cdc.part_prefix("x", "ES", d) + "events.parquet"))
    assert len(ev) == 9 and any(r["src_ts_utc"] is None for r in ev) and any(r["src_ts_utc"] is not None for r in ev)


def test_http_get_retries_1_hace_un_solo_intento_y_el_defecto_tres(monkeypatch):
    import httpx
    from core import http
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda s: None)
    intentos = []

    class Cli:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url, headers=None, params=None):
            intentos.append(1)
            return httpx.Response(429, request=httpx.Request("GET", url))
    monkeypatch.setattr(http.httpx, "Client", Cli)
    with pytest.raises(httpx.HTTPStatusError):
        http.get("http://x", retries=1)
    assert len(intentos) == 1
    intentos.clear()
    with pytest.raises(httpx.HTTPStatusError):
        http.get("http://x")
    assert len(intentos) == 3


def test_force_keyframe_con_confirm_missing_emite_los_tombstones_al_instante(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path))
    cdc.write_cycle(st, "x", "ES", {str(i): (1, "A") for i in range(10)}, "r1", T(0, 1), confirm_missing=True)
    monkeypatch.setenv("FORCE_KEYFRAME", "1")
    assert cdc.write_cycle(st, "x", "ES", {"0": (1, "A")}, "r2", T(1), confirm_missing=True) == 9
    monkeypatch.delenv("FORCE_KEYFRAME")
    assert cdc.write_cycle(st, "x", "ES", {"0": (1, "A")}, "r3", T(2), confirm_missing=True) == 0  # no queda atascada


def test_las_consultas_duckdb_del_readme_funcionan_con_el_layout_real(tmp_path):
    import re
    import duckdb
    st = LocalStorage(str(tmp_path / "backup"))
    cdc.write_cycle(st, "nl_ndw", "NL", {"a": (1, "AVAILABLE"), "b": (5, "CHARGING")}, "r1", T(0, 1))
    cdc.write_cycle(st, "nl_ndw", "NL", {"a": (5, "CHARGING"), "b": (5, "CHARGING")}, "r2", T(1))
    md = open("samples/README.md", encoding="utf-8").read()
    qs = re.findall(r"```sql\n(.*?)```", md, re.S)[0].split(";")
    qs = [q.strip().replace("backup/", str(tmp_path / "backup").replace("\\", "/") + "/") for q in qs if "SELECT" in q]
    assert len(qs) == 2
    tot = {(r[0], r[1]): r[2] for r in duckdb.sql(qs[0]).fetchall()}
    assert tot[("nl_ndw", 5)] == 2  # b en el keyframe + a en el evento
    last = duckdb.sql(qs[1]).fetchall()
    assert len(last) == 2  # a (evento) y b (solo en el keyframe): el keyframe cuenta


def test_coordenadas_de_ultramar_y_oceano_quedan_fuera_pero_canarias_no():
    from core.clean import coord_ok
    assert coord_ok("FR", 48.85, 2.35) and coord_ok("FR", 42.0, 9.0)  # Paris, Corcega
    assert not coord_ok("FR", -17.5, -149.9) and not coord_ok("FR", -21.1, 55.5) and not coord_ok("FR", 16.2, -61.5)  # Polinesia, Reunion, Guadalupe
    assert coord_ok("ES", 40.4, -3.7) and coord_ok("ES", 39.6, 2.9) and coord_ok("ES", 28.1, -15.4) and coord_ok("ES", 35.3, -2.94)
    assert not coord_ok("ES", 36.0, -20.0) and not coord_ok("ES", 0.0, 0.0)


def test_puntos_aislados_en_el_mar_se_detectan_y_las_islas_con_varias_estaciones_no():
    from core.clean import isolated_mask
    tierra = [(48.85 + i * 0.01, 2.35) for i in range(5)]
    canarias = [(28.1 + i * 0.01, -15.4) for i in range(3)]
    golfo = [(45.58, -4.86)]  # a ~250 km de cualquier otro punto
    m = isolated_mask(tierra + canarias + golfo)
    assert m == [False] * 8 + [True]


def test_aislados_exime_laponia_y_melilla_y_es_rapido():
    import time
    from core.clean import isolated_mask
    base = [(48.0 + (i % 300) * 0.002, 2.0 + (i // 300) * 0.002) for i in range(30000)]
    t = time.time()
    m = isolated_mask(base + [(70.08, 27.89), (35.28, -2.94), (45.58, -4.86)])
    assert m[-3:] == [False, False, True] and not any(m[:-3]) and time.time() - t < 5


def test_alemania_aborta_con_error_registrable_antes_del_timeout_de_actions(monkeypatch):
    """2026-12-22: un barrido atascado hasta los 120 min se cancelaba sin dejar rastro en ingestion_runs."""
    from connectors.de_mobidata import connector as D
    clock = iter([0.0, 10.0, D.DEADLINE_S + 5.0, D.DEADLINE_S + 10.0])
    monkeypatch.setattr(D.time, "monotonic", lambda: next(clock, D.DEADLINE_S + 10.0))
    monkeypatch.setattr(D.time, "sleep", lambda s: None)

    class R:
        content, latency_ms = b'{"items": [{"id": 1}], "next_offset": 400}', 1
    monkeypatch.setattr(D.DeMobidata, "_page", lambda self, uid, offset: R())
    with pytest.raises(TimeoutError, match="sin escribir datos parciales"):
        D.DeMobidata()._load("dynamic")
