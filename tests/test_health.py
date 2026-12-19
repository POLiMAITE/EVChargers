"""tools.health muestra los exitos parciales (feeds caidos de uk_ocpi), que ya no ponen nada en rojo."""
from datetime import datetime, timezone

from core.runlog import log_run
from core.storage import LocalStorage
from tools import health


def test_health_muestra_avisos_de_exito_parcial(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LOCAL_ONLY", "1")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    st = LocalStorage(str(tmp_path))
    now = datetime.now(timezone.utc).replace(microsecond=0)
    log_run(st, dict(run_id="a", ts_utc=now, source="uk_ocpi", layer="dynamic", ok=True))
    log_run(st, dict(run_id="b", ts_utc=now.replace(second=(now.second + 1) % 60), source="uk_ocpi", layer="dynamic", ok=True,
                     error="feeds fallidos: shell (RateLimited: shell: HTTP 429); 1404 EVSE con el ultimo estado conocido"))
    health.main()
    out = capsys.readouterr().out
    assert "uk_ocpi" in out and "2/2" in out and "1 aviso(s) de éxito parcial" in out and "shell" in out
