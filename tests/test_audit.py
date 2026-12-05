"""Regresiones de la auditoria 2026-12-04."""
from datetime import datetime, timezone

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
    assert (out[0]["lat"], out[1]["lat"], out[2]["lat"], out[3]["lat"]) == (None, 52.1, None, -20.9)
    assert bad == 2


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
