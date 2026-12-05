from datetime import datetime, timezone

from connectors.ch_ichtanke.connector import ChIchTankeStrom
from core import cdc, schemas as S
from core.storage import LocalStorage

T = lambda h, m=0: datetime(2026, 12, 4, h, m, tzinfo=timezone.utc)


def test_status_mapping():
    c = ChIchTankeStrom()
    assert c.normalize_status("Available") == S.STATUS["AVAILABLE"]
    assert c.normalize_status("OutOfService") == S.STATUS["OUT_OF_ORDER"]
    assert c.normalize_status("algo_nuevo") == S.STATUS["UNKNOWN"]  # codigo no mapeado -> UNKNOWN, nunca se inventa


def test_diff():
    prev = {"a": (1, "Available"), "b": (2, "Occupied")}
    new = {"a": (1, "Available"), "b": (1, "Available"), "c": (2, "Occupied")}
    assert sorted(x[0] for x in cdc.diff(prev, new)) == ["b", "c"]


def test_cdc_keyframe_and_events(tmp_path):
    st = LocalStorage(str(tmp_path))
    s1 = {"a": (1, "Available"), "b": (2, "Occupied")}
    assert cdc.write_cycle(st, "x", "CH", s1, "r1", T(0, 0)) == 2           # keyframe
    assert cdc.write_cycle(st, "x", "CH", s1, "r2", T(0, 15)) == 0          # sin cambios -> nada
    s2 = {"a": (2, "Occupied"), "b": (2, "Occupied")}
    assert cdc.write_cycle(st, "x", "CH", s2, "r3", T(0, 30)) == 1          # solo cambia 'a'
    keys = st.list("dynamic/")
    assert any(k.endswith("keyframe.parquet") for k in keys)
    assert sum("events_" in k for k in keys) == 1
    assert cdc.write_cycle(st, "x", "CH", s2, "r4", datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)) == 2  # keyframe nuevo dia


def test_compaction(tmp_path):
    from jobs.compact import compact_day
    st = LocalStorage(str(tmp_path))
    cdc.write_cycle(st, "x", "CH", {"a": (1, "A")}, "r1", T(0))
    cdc.write_cycle(st, "x", "CH", {"a": (2, "O")}, "r2", T(1))
    cdc.write_cycle(st, "x", "CH", {"a": (1, "A")}, "r3", T(2))
    assert compact_day(st, T(0), sources=["x"]) == 2
    assert sum("events_" in k for k in st.list("dynamic/")) == 0


def test_ci_without_remote_storage_fails(monkeypatch):
    import pytest
    from core.storage import get_storage
    for k in ("HF_TOKEN", "HF_REPO", "S3_BUCKET", "LOCAL_ONLY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(RuntimeError):
        get_storage()


def test_replay_counts_and_nonoperational():
    from datetime import datetime, timezone
    import pyarrow as pa
    from jobs.build_site import replay
    from core import schemas as S
    t = lambda m: datetime(2026, 12, 4, 0, m, tzinfo=timezone.utc)
    rows = [dict(evse_id="a", ts_utc=t(0), status=1, status_raw="AVAILABLE", run_id="r"),
            dict(evse_id="b", ts_utc=t(0), status=0, status_raw="REMOVED", run_id="r"),
            dict(evse_id="a", ts_utc=t(15), status=5, status_raw="CHARGING", run_id="r")]
    tab = pa.Table.from_pylist(rows, schema=S.EVENTS)
    state, series = replay([tab], [t(0), t(15)])
    assert state == {"a": (5, "CHARGING")}            # REMOVED no cuenta
    assert series[0][1] == {1: 1} and series[1][1][5] == 1 and series[1][1][1] == 0


def test_los_tests_no_pueden_salir_a_internet():
    import socket
    import pytest
    with pytest.raises(RuntimeError, match="test bloqueado"):
        socket.create_connection(("www.mapareve.es", 443), timeout=2)


def test_los_tests_no_ven_credenciales_reales():
    import os
    assert not any(os.getenv(k) for k in ("REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3", "HF_TOKEN"))
