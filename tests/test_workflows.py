"""Los workflows son produccion: un YAML invalido o un secreto mal referenciado deja la captura parada sin avisar."""
import glob
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

WF = sorted(glob.glob(str(Path(__file__).resolve().parent.parent / ".github" / "workflows" / "*.yml")))


def test_todos_los_workflows_son_yaml_valido_y_tienen_jobs():
    assert WF
    for f in WF:
        d = yaml.safe_load(open(f, encoding="utf-8"))
        assert d.get("jobs"), f
        assert (d.get(True) or d.get("on")), f  # PyYAML lee la clave `on` como True


def test_acciones_fijadas_por_sha_y_secretos_conocidos():
    known = {"HF_REPO", "HF_TOKEN", "REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3", "KR_API_KEY", "NOBIL_API_KEY", "UK_ECOMOVEMENT_TOKEN", "UK_GRIDSERVE_TOKEN", "UK_SHELL_TOKEN", "UK_UBITRICITY_TOKEN", "AT_ECONTROL_API_KEY", "PL_EIPA_TOKEN", "GITHUB_TOKEN"}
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


def test_workflow_del_reino_unido_activo_con_dos_capturas_catalogo_y_tarifas():
    """Reactivado con Eco-Movement (IONITY UK): 2 capturas dinamicas por hora + catalogo y tarifas diarios."""
    texto = open(Path(WF[0]).parent / "uk.yml", encoding="utf-8").read()
    d = yaml.safe_load(texto)
    on = d.get("on") or d.get(True)
    crons = [s["cron"] for s in on["schedule"]]
    assert crons == ["25 * * * *", "50 4 * * *"] and "workflow_dispatch" in on
    assert d["concurrency"]["group"] == "datalogger-uk" and d["concurrency"]["cancel-in-progress"] is False
    pasos = [s for s in d["jobs"]["capture"]["steps"] if "jobs.run" in s.get("run", "")]
    din = next(s for s in pasos if "dynamic" in s["run"])
    assert "seq 1 $N" in din["run"] and "sleep 1500" in din["run"]
    assert any("static --sources uk_ocpi" in s["run"] for s in pasos)
    assert any("tariffs --sources uk_ocpi" in s["run"] for s in pasos)
    assert d["jobs"]["capture"]["timeout-minutes"] >= 45


def test_workflow_daily_pasa_clave_nobil_para_catalogo():
    texto = open(Path(WF[0]).parent / "daily.yml", encoding="utf-8").read()
    assert "NOBIL_API_KEY: ${{ secrets.NOBIL_API_KEY }}" in texto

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


def test_reve_hace_dos_barridos_por_ejecucion_programada_y_uno_en_manual():
    """El cron de GitHub llega ~1 vez por hora: dos barridos separados dentro del job dan los 2/h previstos. Ejecuta el bash real."""
    import shutil
    import subprocess
    import tempfile
    bash = shutil.which("bash")
    if not bash:
        import pytest
        pytest.skip("bash no disponible")
    d = yaml.safe_load(open(Path(WF[0]).parent / "reve.yml", encoding="utf-8"))
    crons = [s["cron"] for s in (d.get("on") or d.get(True))["schedule"]]
    assert crons == ["10 * * * *", "20 4 * * *"]  # un solo cron horario para el barrido: dos crons con jobs largos duplicarian los barridos
    run = next(s["run"] for s in d["jobs"]["capture"]["steps"] if "seq" in s.get("run", ""))
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "step.sh"
        script.write_text('python(){ echo "BARRIDO $*"; return ${FAIL:-0}; }\nsleep(){ echo "SLEEP $1"; }\n' + run, encoding="utf-8")

        def go(event, fail="0"):
            p = subprocess.run([bash, str(script)], capture_output=True, text=True, env={"EVENT": event, "FAIL": fail, "PATH": "/usr/bin:/bin"})
            return p.returncode, p.stdout
        rc, out = go("schedule")
        assert rc == 0 and out.count("BARRIDO") == 2 and out.count("SLEEP 960") == 1 and "--sources es_reve" in out
        rc, out = go("workflow_dispatch")
        assert rc == 0 and out.count("BARRIDO") == 1 and "SLEEP" not in out
        rc, out = go("schedule", fail="1")
        assert rc == 1 and out.count("BARRIDO") == 2  # un barrido fallido no impide el siguiente, y el job termina en error
    assert d["jobs"]["capture"]["timeout-minutes"] >= 75  # 2 barridos de hasta ~17 min + pausa


def test_site_deploy_depende_de_artifact_uploaded_y_no_de_check_stale():
    """Si check_stale falla (>3 h sin captura), la web debe publicarse igualmente; si falla build_site/upload, deploy se omite."""
    d = yaml.safe_load(open(Path(WF[0]).parent / "site.yml", encoding="utf-8"))
    assert d["concurrency"]["cancel-in-progress"] is False
    build = d["jobs"]["build"]
    assert "artifact_uploaded" in (build.get("outputs") or {})
    assert "steps.upload.outcome == 'success'" in build["outputs"]["artifact_uploaded"]
    deploy_if = str(d["jobs"]["deploy"].get("if", ""))
    assert "!cancelled()" in deploy_if and "needs.build.outputs.artifact_uploaded == 'true'" in deploy_if
    assert "needs.build.result == 'success'" not in deploy_if
    alert_fail = next(s for s in build["steps"] if "--build-failed" in s.get("run", ""))
    assert "steps.check_stale.outcome != 'failure'" in str(alert_fail.get("if", ""))


def test_check_actions_sha_detecta_subaccion_sin_sha_en_accion_compuesta():
    from tools.check_actions_sha import check_composite_yaml
    mal = "runs:\n  using: composite\n  steps:\n    - uses: actions/upload-artifact@v4\n"
    bien = "runs:\n  using: composite\n  steps:\n    - uses: actions/upload-artifact@bbbca2ddaa5d8feaa63e36b76fdaad77386f024f\n"
    assert len(check_composite_yaml("actions/upload-pages-artifact@old", mal)) == 1
    assert check_composite_yaml("actions/upload-pages-artifact@v5", bien) == []


@pytest.mark.parametrize("wf,src", [("at", "at_econtrol"), ("pl", "pl_eipa"), ("pt", "pt_mobie"), ("dk", "dk_spirii")])
def test_fuentes_de_media_hora_hacen_dos_capturas_por_ejecucion_programada(wf, src, tmp_path):
    """Con dos crons por hora y una captura por ejecucion, Austria se quedo en el 58 % (2026-12-29). Ejecuta el bash real."""
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash no disponible")
    d = yaml.safe_load(open(Path(WF[0]).parent / f"{wf}.yml", encoding="utf-8"))
    crons = [s["cron"] for s in (d.get("on") or d.get(True))["schedule"]]
    assert len(crons) == 2 and re.fullmatch(r"\d+ \* \* \* \*", crons[0])
    paso = next(s for s in d["jobs"]["capture"]["steps"] if "seq" in s.get("run", ""))
    assert f"schedule != '{crons[1]}'" in paso["if"] and paso["env"]["EVENT"] == "${{ github.event_name }}"
    script = tmp_path / "step.sh"
    script.write_text('python(){ echo "CAPTURA $*"; return ${FAIL:-0}; }\nsleep(){ echo "SLEEP $1"; }\n' + paso["run"], encoding="utf-8")

    def go(event, fail="0"):
        p = subprocess.run([bash, str(script)], capture_output=True, text=True, env={"EVENT": event, "FAIL": fail, "PATH": "/usr/bin:/bin"})
        return p.returncode, p.stdout.count(f"CAPTURA -m jobs.run dynamic --sources {src}"), p.stdout.count("SLEEP 1500")
    assert go("schedule") == (0, 2, 1) and go("workflow_dispatch") == (0, 1, 0) and go("schedule", "1") == (1, 2, 1)
    assert d["jobs"]["capture"]["timeout-minutes"] >= 45


def test_una_fuente_en_vivo_con_cron_no_se_oculta_al_quedarse_sin_datos():
    """Si estuviera en HIDE_IF_EMPTY, tras ~2 dias caida desapareceria de la web y su alerta se cerraria sola (uk_ocpi, 2026-12-29)."""
    from jobs.build_site import HIDE_IF_EMPTY, SOURCES
    programadas = set()
    for f in WF:
        txt = open(f, encoding="utf-8").read()
        on = yaml.safe_load(txt).get(True) or {}
        if "schedule" in on:
            programadas |= set(re.findall(r"dynamic --sources ([a-z_]+)", txt))
    assert {"uk_ocpi", "at_econtrol", "es_reve"} <= programadas
    assert not {s for s in HIDE_IF_EMPTY if SOURCES[s][2]} & programadas
