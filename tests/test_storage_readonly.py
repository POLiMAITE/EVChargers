"""Pruebas de modo solo lectura en HFStorage y get_storage (prerequisito de HF_TOKEN_READ)."""
import huggingface_hub
import pytest

from core.storage import HFStorage, get_storage
from jobs import check as check_mod


def test_hf_storage_read_only_no_llama_create_repo_y_bloquea_escrituras(monkeypatch):
    llamadas = []

    class FakeApi:
        def __init__(self, token=None):
            self.token = token

        def create_repo(self, *a, **k):
            llamadas.append("create_repo")
            raise PermissionError("403 Forbidden: read-only token")

        def list_repo_tree(self, *a, **k):
            return iter(())

    monkeypatch.setattr(huggingface_hub, "HfApi", FakeApi)
    st = HFStorage("POLiMAITE/test", "hf_read_only_token", read_only=True)
    assert llamadas == []  # nunca invoca create_repo en modo solo lectura
    assert st.list("meta/") == []
    with pytest.raises(PermissionError):
        st.put("a.txt", b"x")
    with pytest.raises(PermissionError):
        st.delete("a.txt")
    with pytest.raises(PermissionError):
        st.flush()


def test_get_storage_read_only_prefiere_hf_token_read_y_escritura_lo_ignora(monkeypatch):
    tokens_usados = []

    class FakeApi:
        def __init__(self, token=None):
            tokens_usados.append(token)

        def create_repo(self, *a, **k):
            raise PermissionError("no deberia llamarse en read_only")

    monkeypatch.setattr(huggingface_hub, "HfApi", FakeApi)
    monkeypatch.delenv("LOCAL_ONLY", raising=False)
    monkeypatch.setenv("HF_REPO", "POLiMAITE/test")
    monkeypatch.setenv("HF_TOKEN_READ", "hf_solo_lectura")
    monkeypatch.setenv("HF_TOKEN", "hf_escritura")

    st_ro = get_storage(read_only=True)
    assert isinstance(st_ro, HFStorage) and st_ro.read_only is True and st_ro.token == "hf_solo_lectura"

    monkeypatch.setenv("HF_READ_ONLY", "1")
    st_env = get_storage()
    assert isinstance(st_env, HFStorage) and st_env.read_only is True and st_env.token == "hf_solo_lectura"
    monkeypatch.delenv("HF_READ_ONLY", raising=False)

    # Sin read_only ni HF_TOKEN (solo HF_TOKEN_READ), no abre escritura con el token de lectura
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    st_default = get_storage()
    assert not isinstance(st_default, HFStorage)

    # En GitHub Actions sin HF_TOKEN de escritura debe fallar en rojo aunque exista HF_TOKEN_READ
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(RuntimeError):
        get_storage()


def test_jobs_check_read_only_no_escribe(monkeypatch):
    class FakeRO:
        def put(self, *a, **k):
            raise AssertionError("put no debe llamarse en --read-only")

        def delete(self, *a, **k):
            raise AssertionError("delete no debe llamarse en --read-only")

        def flush(self, *a, **k):
            raise AssertionError("flush no debe llamarse en --read-only")

        def list(self, prefix):
            return ["meta/ingestion_runs/date=2026-12-08/runs.parquet"]

    monkeypatch.setattr(check_mod, "load_dotenv", lambda: None)
    monkeypatch.setattr(check_mod, "get_storage", lambda read_only=False: FakeRO() if read_only else None)
    assert check_mod.main(["--read-only"]) == 0
