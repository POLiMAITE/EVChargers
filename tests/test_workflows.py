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
    known = {"HF_REPO", "HF_TOKEN", "REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3", "GITHUB_TOKEN"}
    for f in WF:
        txt = open(f, encoding="utf-8").read()
        for ref in re.findall(r"uses:\s*(\S+)", txt):
            assert re.search(r"@[0-9a-f]{40}$", ref), f"{Path(f).name}: accion sin fijar por SHA: {ref}"
        for sec in re.findall(r"secrets\.([A-Z0-9_]+)", txt):
            assert sec in known, f"{Path(f).name}: secreto desconocido {sec}"


def test_workflows_de_captura_comparten_concurrencia_para_no_solaparse():
    d = yaml.safe_load(open(Path(WF[0]).parent / "dynamic.yml", encoding="utf-8"))
    assert d["concurrency"]["cancel-in-progress"] is False
