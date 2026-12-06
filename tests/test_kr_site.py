"""Corea esta preparada pero oculta en la web hasta tener su primera captura correcta."""
from datetime import datetime, timezone

from core import cdc
from core.storage import LocalStorage
from jobs import build_site as B


def test_corea_no_aparece_hasta_tener_datos_y_luego_si(tmp_path):
    st = LocalStorage(str(tmp_path))
    out = tmp_path / "out"
    s = B.build(st, out)
    assert "kr_ev" not in [x["id"] for x in s["sources"]]
    ts = datetime.now(timezone.utc).replace(microsecond=0)
    cdc.write_cycle(st, "kr_ev", "KR", {"S1-01": (1, "2", None), "S1-02": (5, "3", None)}, "r1", ts)
    from core import schemas as S
    rec = dict(run_id="r1", ts_utc=ts, source="kr_ev", layer="dynamic", ok=True, latency_ms=10, http_status=200, records=2,
               pct_null=0.0, pct_unknown=0.0, events_written=2, bytes_downloaded=1, error=None, n_dups=0, n_invalid=0)
    st.put(f"meta/ingestion_runs/date={ts:%Y-%m-%d}/{ts:%H%M%S}_kr_ev_dynamic_r1.parquet", S.to_parquet_bytes([rec], S.RUNS))
    s2 = B.build(st, tmp_path / "out2")
    assert "kr_ev" in [x["id"] for x in s2["sources"]]
