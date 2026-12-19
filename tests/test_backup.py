"""jobs.backup: copia de solo anadir, manifiesto SHA-256, superconjunto, lectura DuckDB, token de solo lectura y ping (auditoria 2026-12-19)."""
import json
from datetime import datetime, timezone

import pytest

from core import schemas as S
from jobs import backup as BK

KF = "dynamic/source=x/country=NL/year=2026/month=12/day=04/keyframe.parquet"


def _kf_bytes(n=3):
    ts = datetime(2026, 12, 4, 0, 5, tzinfo=timezone.utc)
    rows = [dict(evse_id=f"e{i}", ts_utc=ts, status=1, status_raw="AVAILABLE", run_id="r", src_ts_utc=None) for i in range(n)]
    return S.to_parquet_bytes(rows, S.EVENTS)


@pytest.fixture
def fake_hf(monkeypatch):
    """snapshot_download falso: escribe `files` (dict ruta->bytes) en local_dir y registra el token usado."""
    state = {"files": {KF: _kf_bytes(), "meta/runs.parquet": b"datos"}, "tokens": []}

    def fake(repo_id, repo_type, token, local_dir):
        state["tokens"].append(token)
        from pathlib import Path
        for rel, data in state["files"].items():
            p = Path(local_dir) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists() or p.read_bytes() != data:
                p.write_bytes(data)
        return local_dir
    import huggingface_hub
    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake)
    monkeypatch.setenv("HF_REPO", "u/r")
    monkeypatch.setenv("HF_TOKEN", "tok_escritura")
    return state


def test_primera_copia_escribe_manifiesto_info_y_lee_con_duckdb(tmp_path, fake_hf, capsys):
    assert BK.main(["--dest", str(tmp_path)]) == 0
    m = json.loads((tmp_path / BK.MANIFEST).read_text(encoding="utf-8"))
    assert set(m) == {KF, "meta/runs.parquet"} and all(len(e["sha256"]) == 64 for e in m.values())
    info = (tmp_path / "BACKUP_INFO.txt").read_text(encoding="utf-8")
    assert "ficheros=2" in info and "3 filas" in info
    assert "OK" in capsys.readouterr().out


def test_prefiere_el_token_de_solo_lectura(tmp_path, fake_hf, monkeypatch):
    BK.main(["--dest", str(tmp_path)])
    monkeypatch.setenv("HF_TOKEN_READ", "tok_lectura")
    BK.main(["--dest", str(tmp_path)])
    assert fake_hf["tokens"] == ["tok_escritura", "tok_lectura"]


def test_copia_de_solo_anadir_lo_borrado_en_origen_se_conserva(tmp_path, fake_hf):
    BK.main(["--dest", str(tmp_path)])
    del fake_hf["files"]["meta/runs.parquet"]                 # compact lo borra en Hugging Face
    fake_hf["files"]["meta/runs2.parquet"] = b"nuevo"
    assert BK.main(["--dest", str(tmp_path)]) == 0
    m = json.loads((tmp_path / BK.MANIFEST).read_text(encoding="utf-8"))
    assert (tmp_path / "meta/runs.parquet").exists() and set(m) == {KF, "meta/runs.parquet", "meta/runs2.parquet"}
    assert "nuevos=1" in (tmp_path / "BACKUP_INFO.txt").read_text(encoding="utf-8")


EV = "dynamic/source=x/country=NL/year=2026/month=12/day=04/events_000100.parquet"


def test_detecta_fichero_desaparecido_y_tamano_cambiado_solo_en_inmutables(tmp_path, fake_hf, capsys):
    fake_hf["files"][EV] = b"AAAA"
    BK.main(["--dest", str(tmp_path)])
    (tmp_path / "meta/runs.parquet").write_bytes(b"mutable y distinto")                  # mutable: se reescribe en origen sin problema
    fake_hf["files"]["meta/runs.parquet"] = b"mutable y distinto"
    assert BK.main(["--dest", str(tmp_path)]) == 0 and "mutable(s) reescrito(s)" in capsys.readouterr().out
    (tmp_path / EV).write_bytes(b"AAAAB")                                                # inmutable con otro tamano = corrupcion
    fake_hf["files"][EV] = b"AAAAB"
    assert BK.main(["--dest", str(tmp_path), "--verify-only"]) == 2 and f"tamano distinto {EV}" in capsys.readouterr().out
    (tmp_path / EV).write_bytes(b"AAAA")
    (tmp_path / "meta/runs.parquet").unlink()                                            # cualquier fichero que desaparece es problema
    assert BK.main(["--dest", str(tmp_path), "--verify-only"]) == 2 and "falta meta/runs.parquet" in capsys.readouterr().out


def test_full_verify_detecta_corrupcion_del_mismo_tamano_y_el_manifiesto_no_la_absorbe(tmp_path, fake_hf, capsys):
    fake_hf["files"][EV] = b"AAAA"
    BK.main(["--dest", str(tmp_path)])
    (tmp_path / EV).write_bytes(b"BBBB")                                                 # mismo tamano, otro contenido
    assert BK.main(["--dest", str(tmp_path), "--verify-only"]) == 0                      # la verificacion rapida no lo ve...
    m = json.loads((tmp_path / BK.MANIFEST).read_text(encoding="utf-8"))
    assert m[EV]["sha256"] == __import__("hashlib").sha256(b"AAAA").hexdigest()           # el manifiesto no absorbio la corrupcion
    assert BK.main(["--dest", str(tmp_path), "--verify-only", "--full-verify"]) == 2     # ...la completa si, y el manifiesto conservo el hash original
    assert f"SHA-256 distinto {EV}" in capsys.readouterr().out


def test_parquet_corrupto_falla_la_lectura_duckdb(tmp_path, fake_hf, capsys):
    fake_hf["files"][KF] = b"esto no es parquet"
    assert BK.main(["--dest", str(tmp_path)]) == 3 and "LECTURA DuckDB" in capsys.readouterr().out
    assert not (tmp_path / BK.MANIFEST).exists()              # no se da por buena una copia ilegible


def test_ping_de_healthchecks_ok_y_fail(tmp_path, fake_hf, monkeypatch):
    import httpx
    urls = []
    monkeypatch.setattr(httpx, "get", lambda u, timeout: urls.append(u))
    monkeypatch.setenv("HEALTHCHECK_URL", "https://hc.test/uuid")
    BK.main(["--dest", str(tmp_path)])
    fake_hf["files"][KF] = b"roto"
    BK.main(["--dest", str(tmp_path / "b2")])
    assert urls == ["https://hc.test/uuid", "https://hc.test/uuid/fail"]


def test_sin_credenciales_devuelve_1(tmp_path, monkeypatch):
    for k in ("HF_REPO", "HF_TOKEN", "HF_TOKEN_READ"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(BK, "load_dotenv", lambda: None)
    assert BK.main(["--dest", str(tmp_path)]) == 1
