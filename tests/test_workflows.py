"""Los workflows son produccion: un YAML invalido o un secreto mal referenciado deja la captura parada sin avisar."""
import glob
import re
from pathlib import Path

import yaml

WF = sorted(glob.glob(str(Path(__file__).resolve().parent.parent / ".github" / "workflows" / "*.yml")))


def test_todos_los_workflows_son_yaml_valido_y_tienen_jobs():
    assert WF
    for f in WF:
        d = yaml.safe_load(open(f, encoding="utf-8"))
        assert d.get("jobs"), f
        assert (d.get(True) or d.get("on")), f  # PyYAML lee la clave `on` como True


def test_acciones_fijadas_por_sha_y_secretos_conocidos():
    known = {"HF_REPO", "HF_TOKEN", "REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3", "KR_API_KEY", "UK_ECOMOVEMENT_TOKEN", "UK_GRIDSERVE_TOKEN", "GITHUB_TOKEN"}
    for f in WF:
        txt = open(f, encoding="utf-8").read()
        for ref in re.findall(r"uses:\s*(\S+)", txt):
            assert re.search(r"@[0-9a-f]{40}$", ref), f"{Path(f).name}: accion sin fijar por SHA: {ref}"
        for sec in re.findall(r"secrets\.([A-Z0-9_]+)", txt):
            assert sec in known, f"{Path(f).name}: secreto desconocido {sec}"


def test_workflows_de_captura_comparten_concurrencia_para_no_solaparse():
    d = yaml.safe_load(open(Path(WF[0]).parent / "dynamic.yml", encoding="utf-8"))
    assert d["concurrency"]["cancel-in-progress"] is False


def test_el_bucle_de_dynamic_ejecuta_n_ciclos_segun_el_evento_y_pasa_las_fuentes():
    """Ejecuta de verdad el script bash del paso (python y sleep simulados)."""
    import shutil
    import subprocess
    import tempfile
    bash = shutil.which("bash")
    if not bash:
        import pytest
        pytest.skip("bash no disponible")
    d = yaml.safe_load(open(Path(WF[0]).parent / "dynamic.yml", encoding="utf-8"))
    run = next(s["run"] for s in d["jobs"]["capture"]["steps"] if "seq" in s.get("run", ""))
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "step.sh"
        script.write_text('python(){ echo "CAPTURA $*"; return ${FAIL:-0}; }\nsleep(){ echo "SLEEP $1"; }\n' + run, encoding="utf-8")

        def go(event, sources="", fail="0"):
            env = {"EVENT": event, "SOURCES": sources, "FAIL": fail, "PATH": "/usr/bin:/bin"}
            p = subprocess.run([bash, str(script)], capture_output=True, text=True, env=env)
            return p.returncode, p.stdout
        rc, out = go("schedule")
        assert rc == 0 and out.count("CAPTURA") == 4 and out.count("SLEEP 840") == 3
        rc, out = go("workflow_dispatch")
        assert rc == 0 and out.count("CAPTURA") == 1 and "SLEEP" not in out
        rc, out = go("workflow_dispatch", sources="nl_ndw")
        assert "--sources nl_ndw" in out
        rc, out = go("schedule", fail="1")
        assert rc == 1 and out.count("CAPTURA") == 4  # un ciclo fallido no impide el siguiente, y el job termina en error


def test_workflow_de_corea_es_solo_manual_hasta_activarlo():
    d = yaml.safe_load(open(Path(WF[0]).parent / "kr.yml", encoding="utf-8"))
    on = d.get("on") or d.get(True)  # PyYAML lee «on» como True
    assert "schedule" not in on and "workflow_dispatch" in on  # sin cron: no falla cada 2 h sin clave
    assert d["concurrency"]["group"] == "datalogger-kr" and d["concurrency"]["cancel-in-progress"] is False


def test_workflow_del_reino_unido_dinamico_cada_30_min_y_catalogo_diario():
    d = yaml.safe_load(open(Path(WF[0]).parent / "uk.yml", encoding="utf-8"))
    on = d.get("on") or d.get(True)
    crons = [s["cron"] for s in on["schedule"]]
    assert "25,55 * * * *" in crons and "50 4 * * *" in crons
    assert d["concurrency"]["group"] == "datalogger-uk" and d["concurrency"]["cancel-in-progress"] is False
    pasos = [s for s in d["jobs"]["capture"]["steps"] if "jobs.run" in s.get("run", "")]
    assert any("static" in s["run"] and "50 4 * * *" in s["if"] for s in pasos)  # el catalogo solo con el cron diario


def test_ci_ejecuta_los_tests_unitarios_y_el_navegador_en_trabajos_separados():
    d = yaml.safe_load(open(Path(WF[0]).parent / "ci.yml", encoding="utf-8"))
    assert set(d["jobs"]) == {"test", "e2e"}
    run = lambda j: " ".join(s.get("run", "") for s in d["jobs"][j]["steps"])
    assert "--ignore=tests/e2e" in run("test") and "playwright install --with-deps chromium" in run("e2e") and "tests/e2e" in run("e2e")


def test_los_datos_de_ejemplo_de_las_pruebas_de_navegador_estan_versionados():
    """Una carpeta `data/` la ignora .gitignore: las pruebas pasaban en local y fallaban en el CI por no haberse subido."""
    import subprocess
    raiz = Path(__file__).resolve().parent.parent
    out = subprocess.run(["git", "ls-files", "tests/e2e/fixtures"], cwd=raiz, capture_output=True, text=True).stdout
    for f in ("summary.json", "series.json", "points.json"):
        assert f"tests/e2e/fixtures/web_data/{f}" in out, f
