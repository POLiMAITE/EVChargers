"""Vigilancia (auditoria 2026-12-29): una averia no puede cerrar su propia alerta, ocultarse ni publicar una web vacia."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from connectors.uk_ocpi.connector import FEEDS_KEY
from core import cdc, schemas as S
from core.storage import HFStorage, LocalStorage
from jobs import build_site as B
from jobs.alerts import find_problems
from jobs.check_stale import main as check_stale

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


def _run(st, src, ts, ok=True, layer="dynamic"):
    rec = dict(run_id="r", ts_utc=ts, source=src, layer=layer, ok=ok, latency_ms=1, http_status=200, records=1)
    st.put(f"meta/ingestion_runs/date={ts:%Y-%m-%d}/{ts:%H%M%S}_{src}_{layer}_r.parquet",
           S.to_parquet_bytes([{k: rec.get(k) for k in S.RUNS.names}], S.RUNS))


def _captura(st, src, cc, ts):
    cdc.write_cycle(st, src, cc, {f"{src}-1": (1, "AVAILABLE")}, "r", ts)
    _run(st, src, ts)


def _estatico(st, src, cc, lat, lon, data=None):
    row = dict(source=src, country=cc, station_id="s", evse_id=f"{src}-1", lat=lat, lon=lon, max_power_kw=22.0)
    st.put(f"static/source={src}/capture_date=2026-12-29/static.parquet", data or S.to_parquet_bytes([row], S.STATIC))


@pytest.mark.parametrize("horas", [20, 60, 24 * 10])
def test_reino_unido_caido_sigue_en_la_web_y_en_la_alerta_por_mucho_que_dure(tmp_path, horas):
    st = LocalStorage(str(tmp_path / "d"))
    _captura(st, "uk_ocpi", "GB", NOW - timedelta(hours=horas))
    s = B.build(st, tmp_path / "o", NOW)
    assert "uk_ocpi" in [e["id"] for e in s["sources"]]
    assert "uk_ocpi" in [p["id"] for p in find_problems(s)]


def test_un_operador_caido_se_avisa_aunque_la_fuente_siga_capturando(tmp_path):
    st = LocalStorage(str(tmp_path / "d"))
    _captura(st, "uk_ocpi", "GB", NOW - timedelta(minutes=10))
    hace = lambda h: (NOW - timedelta(hours=h)).isoformat()
    st.put(FEEDS_KEY, json.dumps({"gridserve": {"name": "GRIDSERVE", "ok": hace(0.2)}, "shell": {"name": "Shell Recharge", "ok": hace(30)},
                                  "corto": {"name": "Corte breve", "ok": hace(3.5)}, "nunca": {"name": "Nunca", "ok": None}}).encode())
    s = B.build(st, tmp_path / "o", NOW)
    uk = next(e for e in s["sources"] if e["id"] == "uk_ocpi")
    assert [f["id"] for f in uk["feeds_down"]] == ["shell", "corto", "nunca"]                # la web lo dice desde que caduca (3 h)
    ids = [p["id"] for p in find_problems(s)]
    assert "uk_ocpi:shell" in ids and "uk_ocpi:nunca" in ids and "uk_ocpi" not in ids
    assert "uk_ocpi:corto" not in ids                                                         # y el issue se abre a partir de 4 h


def test_fuentes_no_publicadas_se_vigilan_sin_aparecer_en_la_web(tmp_path):
    st = LocalStorage(str(tmp_path / "d"))
    _captura(st, "nl_ndw", "NL", NOW - timedelta(minutes=5))
    _run(st, "pl_eipa", NOW - timedelta(minutes=20))
    _run(st, "pt_mobie", NOW - timedelta(hours=9))
    s = B.build(st, tmp_path / "o", NOW)
    assert not set(B.WATCH_ONLY) & {e["id"] for e in s["sources"]}
    ids = [p["id"] for p in find_problems(s)]
    assert "pl_eipa" not in ids and "pt_mobie" in ids and "dk_spirii" in ids
    assert "evse" not in json.dumps(s["watched"])  # solo salud de la captura: su licencia no esta confirmada
    assert check_stale(str(tmp_path / "o" / "data" / "summary.json")) == 1


def test_un_catalogo_de_reve_corrupto_no_tumba_la_web_y_se_usa_el_de_la_dgt(tmp_path):
    st = LocalStorage(str(tmp_path / "d"))
    _captura(st, "nl_ndw", "NL", NOW - timedelta(minutes=5))
    _estatico(st, "es_nap", "ES", 40.4, -3.7)
    _estatico(st, "es_reve", "ES", 40.4, -3.7)
    ids = lambda s: [e["id"] for e in s["sources"]]
    s = B.build(st, tmp_path / "o", NOW)
    assert "es_reve" in ids(s) and "es_nap" not in ids(s)  # REVE sustituye al catalogo de la DGT
    _estatico(st, "es_reve", "ES", 0, 0, data=b"esto no es parquet")
    s = B.build(st, tmp_path / "o2", NOW)
    assert "nl_ndw" in ids(s) and "es_nap" in ids(s) and "es_reve" in s["build_errors"]


def test_sin_ningun_dato_no_se_publica(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path / "d"))
    monkeypatch.setattr(B, "get_storage", lambda read_only: st)
    monkeypatch.setattr("sys.argv", ["build_site", "--out", str(tmp_path / "o")])
    assert B.main() == 1
    _captura(st, "nl_ndw", "NL", datetime.now(timezone.utc).replace(microsecond=0))
    assert B.main() == 0


def test_hf_sin_acceso_al_repositorio_es_un_error_y_no_un_almacen_vacio(monkeypatch):
    import httpx
    from huggingface_hub.utils import EntryNotFoundError, RepositoryNotFoundError
    resp = httpx.Response(404, request=httpx.Request("GET", "https://huggingface.co/x"), headers={"x-error-code": "RepoNotFound"})

    class Api:
        exc = RepositoryNotFoundError("sin acceso", response=resp)

        def list_repo_tree(self, *a, **k):
            raise self.exc
    st = HFStorage("u/r", "t", api=Api())
    with pytest.raises(RepositoryNotFoundError):
        st.list("dynamic/")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: resp)
    with pytest.raises(PermissionError):
        st.get("state/x.json")
    Api.exc = EntryNotFoundError("carpeta inexistente")
    assert st.list("dynamic/") == []
    monkeypatch.setattr(httpx, "get", lambda *a, **k: httpx.Response(404, request=resp.request, headers={"x-error-code": "EntryNotFound"}))
    assert st.get("state/x.json") is None
