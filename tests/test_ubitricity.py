from datetime import datetime, timedelta, timezone

import pytest

from connectors.uk_ubitricity.connector import UkUbitricity
from core import cdc
from core.schemas import STATUS
from core.storage import LocalStorage


class _R:
    status, latency_ms, nbytes, content = 200, 1, 10, b""


def _loc(eid, status):
    return {"id": "L" + eid, "evses": [{"evse_id": eid, "status": status}]}


def test_completo_y_luego_solo_cambios(tmp_path, monkeypatch):
    st, c, seen = LocalStorage(str(tmp_path)), UkUbitricity(), []
    docs = [[_loc("A", "AVAILABLE"), _loc("B", "AVAILABLE")], [_loc("B", "CHARGING")], [_loc("A", "AVAILABLE")]]
    monkeypatch.setattr(c, "_load", lambda kind, extra=None: (seen.append(extra), (docs.pop(0), _R()))[1])
    c.storage = st
    t0 = datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc)
    first = c.fetch_dynamic(t0).data
    cdc.write_cycle(st, c.name, c.country, first, "r1", t0)
    second = c.fetch_dynamic(t0 + timedelta(minutes=30)).data
    assert seen == [None, {"date_from": "2026-12-22T09:50:00Z"}]
    assert second["A"][0] == STATUS["AVAILABLE"] and second["B"][0] == STATUS["CHARGING"]
    cdc.write_cycle(st, c.name, c.country, second, "r2", t0 + timedelta(minutes=30))
    third = c.fetch_dynamic(t0 + timedelta(hours=25)).data   # toca barrido completo: B ya no existe
    assert seen[-1] is None and list(third) == ["A"]


def test_completo_vacio_no_deja_marca(tmp_path, monkeypatch):
    st, c = LocalStorage(str(tmp_path)), UkUbitricity()
    monkeypatch.setattr(c, "_load", lambda kind, extra=None: ([], _R()))
    c.storage = st
    with pytest.raises(ValueError):
        c.fetch_dynamic(datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc))
    assert st.get("state/uk_ubitricity_sync.json") is None


def test_usa_solo_su_feed():
    assert [f["id"] for f in UkUbitricity()._feeds()] == ["ubitricity"]
