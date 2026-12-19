"""Guarda de catalogos parciales (estatico/tarifas) y flush de HFStorage con reintentos (auditoria 2026-12-19)."""
import httpx
import pytest

from connectors.base import Connector, Fetched
from core import cdc
from core.storage import HFStorage, LocalStorage
from jobs.run import run_layer


def _row(i):
    return dict(source="x_test", country="NL", station_id=f"s{i}", evse_id=f"e{i}", lat=52.0, lon=5.0, operator="o", address="a",
                postcode="1", municipality="m", region=None, max_power_kw=22.0, current_type="AC", connector_types="T2",
                access_24h=True, tariff_ids=None)


class Cat(Connector):
    name, country, layers = "x_test", "NL", ("static",)
    n = 100

    def fetch_static(self):
        return Fetched([_row(i) for i in range(self.n)])


def _run(st, n):
    c = Cat(); c.n = n
    return run_layer(st, c, "static")


def test_catalogo_truncado_no_sustituye_al_bueno(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path))
    assert _run(st, 100) is True
    assert st.get("state/static_count_x_test.txt") == b"100"
    assert _run(st, 30) is False                                   # 30 < 50 % de 100: parcial, no se escribe
    assert st.get("state/static_count_x_test.txt") == b"100"
    assert len(st.list("static/source=x_test/")) == 1
    assert _run(st, 60) is True                                    # una bajada moderada si es valida
    monkeypatch.setenv("FORCE_KEYFRAME", "1")
    assert _run(st, 10) is True                                    # forzado: el cambio es real


def test_siembra_el_recuento_si_faltaba_y_hash_igual(tmp_path):
    st = LocalStorage(str(tmp_path))
    _run(st, 100)
    st.delete("state/static_count_x_test.txt")                     # captura anterior a la guarda
    assert _run(st, 100) is True
    assert st.get("state/static_count_x_test.txt") == b"100"


class Api:
    def __init__(self, fails):
        self.fails, self.commits = list(fails), []

    def create_commit(self, repo, ops, repo_type, commit_message):
        if self.fails:
            raise self.fails.pop(0)
        self.commits.append([getattr(o, "path_in_repo", None) for o in ops])

    def list_repo_tree(self, *a, **k):
        return iter(())


def _http_err(code):
    req = httpx.Request("POST", "https://hf.test/commit")
    return httpx.HTTPStatusError(str(code), request=req, response=httpx.Response(code, request=req))


def test_flush_reintenta_ante_429_y_5xx_y_errores_de_red(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)
    api = Api([_http_err(429), _http_err(503), httpx.ConnectError("x")])
    st = HFStorage("u/r", "t", api=api)
    st.put("a.bin", b"1")
    st.flush()
    assert len(api.commits) == 1 and st.pending == {}


def test_flush_no_reintenta_un_4xx_ni_pierde_lo_pendiente(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)
    api = Api([_http_err(403)])
    st = HFStorage("u/r", "t", api=api)
    st.put("a.bin", b"1")
    with pytest.raises(httpx.HTTPStatusError):
        st.flush()
    assert st.pending == {"a.bin": b"1"} and api.commits == []


def test_flush_agota_los_reintentos_y_propaga(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)
    st = HFStorage("u/r", "t", api=Api([_http_err(500)] * 5))
    st.put("a.bin", b"1")
    with pytest.raises(httpx.HTTPStatusError):
        st.flush()


def test_flush_altas_antes_que_borrados_y_lotes_ya_confirmados_salen_de_pending(monkeypatch):
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)
    api = Api([])
    st = HFStorage("u/r", "t", api=api)
    st.MAX_OPS = 2
    st.delete("old1.bin"); st.put("new1.bin", b"1"); st.delete("old2.bin"); st.put("new2.bin", b"2")
    st.flush()
    flat = [p for c in api.commits for p in c]
    assert flat[:2] == ["new1.bin", "new2.bin"] and set(flat[2:]) == {"old1.bin", "old2.bin"}
    # un fallo en el 2.o lote conserva solo lo no confirmado
    api2 = Api([])
    st2 = HFStorage("u/r", "t", api=api2); st2.MAX_OPS = 2
    st2.put("a", b"1"); st2.put("b", b"2"); st2.put("c", b"3")
    orig = api2.create_commit
    calls = []

    def flaky(repo, ops, repo_type, commit_message):
        calls.append(1)
        if len(calls) >= 2:
            raise _http_err(403)
        return orig(repo, ops, repo_type, commit_message)
    api2.create_commit = flaky
    with pytest.raises(httpx.HTTPStatusError):
        st2.flush()
    assert st2.pending == {"c": b"3"}


def test_compact_pospone_si_falta_un_fichero_listado_en_vez_de_abortar(tmp_path):
    import io
    import pyarrow as pa
    import pyarrow.parquet as pq
    from jobs.compact import _merge
    st = LocalStorage(str(tmp_path))
    buf = io.BytesIO(); pq.write_table(pa.table({"ts_utc": [1], "evse_id": ["a"]}), buf)
    st.put("d/events_000001.parquet", buf.getvalue())
    assert _merge(st, ["d/events_000001.parquet", "d/events_000002.parquet"], "d/events.parquet") is False   # el 2.o no existe
    assert st.get("d/events.parquet") is None and st.get("d/events_000001.parquet") is not None              # nada se borra ni se escribe
    st.put("d/events_000002.parquet", buf.getvalue())
    assert _merge(st, ["d/events_000001.parquet", "d/events_000002.parquet"], "d/events.parquet") is True
    assert st.get("d/events_000001.parquet") is None and pq.read_table(io.BytesIO(st.get("d/events.parquet"))).num_rows == 2


def test_keyframe_listado_pero_no_descargable_no_se_reescribe(tmp_path):
    from datetime import datetime, timezone
    st = LocalStorage(str(tmp_path))
    t = datetime(2026, 12, 4, 0, 5, tzinfo=timezone.utc)
    cdc.write_cycle(st, "x", "NL", {"a": (1, "AVAILABLE")}, "r1", t)
    kf = "dynamic/source=x/country=NL/year=2026/month=12/day=04/keyframe.parquet"
    assert st.get(kf) is not None
    real_get = st.get
    st.get = lambda k: None if k == kf else real_get(k)   # 404 transitorio: el listado lo ve, la descarga falla
    with pytest.raises(RuntimeError, match="no se reescribe"):
        cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING")}, "r2", t.replace(minute=20))
    with pytest.raises(RuntimeError, match="no se pudo leer"):
        cdc.load_state(st, "dynamic/source=x/country=NL/year=2026/month=12/day=04/")
    st.get = real_get                                      # sin fallo: comportamiento normal
    assert cdc.write_cycle(st, "x", "NL", {"a": (5, "CHARGING")}, "r3", t.replace(minute=30)) == 1
