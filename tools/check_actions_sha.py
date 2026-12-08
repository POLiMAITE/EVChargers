"""Comprueba que las acciones fijadas por SHA en .github/workflows/*.yml no llamen a sub-acciones sin SHA.

    python -m tools.check_actions_sha

Usa la API de GitHub (con GH_TOKEN / GITHUB_TOKEN si existe) para inspeccionar `action.yml` / `action.yaml`
de cada accion usada; si es `composite`, exige que todas las sub-acciones externas lleven SHA de 40 hex.
"""
import base64
import os
import re
import sys
from pathlib import Path

import httpx
import yaml

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.MULTILINE)


def collect_refs(wf_dir: Path) -> set[tuple[str, str]]:
    refs: set[tuple[str, str]] = set()
    for p in sorted(wf_dir.glob("*.yml")):
        txt = p.read_text(encoding="utf-8")
        for ref in USES_RE.findall(txt):
            if ref.startswith(("./", "docker://")):
                continue
            if "@" not in ref:
                raise ValueError(f"{p.name}: accion sin version/SHA: {ref}")
            action, sha = ref.rsplit("@", 1)
            if not SHA_RE.match(sha):
                raise ValueError(f"{p.name}: accion sin fijar por SHA de 40 hex: {ref}")
            refs.add((action, sha))
    return refs


def check_composite_yaml(action_ref: str, content: str) -> list[str]:
    doc = yaml.safe_load(content) or {}
    runs = doc.get("runs") or {}
    if runs.get("using") != "composite":
        return []
    bad = []
    for step in runs.get("steps") or []:
        uses = step.get("uses")
        if not uses or uses.startswith(("./", "docker://")):
            continue
        if "@" not in uses or not SHA_RE.match(uses.rsplit("@", 1)[1]):
            bad.append(f"{action_ref} invoca sub-accion sin SHA: {uses}")
    return bad


def fetch_action_yml(client: httpx.Client, action: str, sha: str) -> str | None:
    parts = action.split("/")
    repo = "/".join(parts[:2])
    sub = "/".join(parts[2:])
    prefix = f"{sub}/" if sub else ""
    for fname in ("action.yml", "action.yaml"):
        r = client.get(f"https://api.github.com/repos/{repo}/contents/{prefix}{fname}", params={"ref": sha})
        if r.status_code == 200:
            data = r.json()
            return base64.b64decode(data["content"]).decode("utf-8")
        if r.status_code != 404:
            r.raise_for_status()
    return None


def main(wf_dir: Path | None = None) -> int:
    wf_dir = wf_dir or Path(__file__).resolve().parent.parent / ".github" / "workflows"
    refs = sorted(collect_refs(wf_dir))
    token = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "evchargers-sha-check"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    errors: list[str] = []
    with httpx.Client(headers=headers, timeout=30) as client:
        for action, sha in refs:
            yml = fetch_action_yml(client, action, sha)
            if yml is not None:
                errors.extend(check_composite_yaml(f"{action}@{sha[:12]}", yml))
    if errors:
        for err in errors:
            print(f"[check_actions_sha] ERROR: {err}")
        return 1
    print(f"[check_actions_sha] OK: {len(refs)} acciones verificadas (incl. sub-acciones compuestas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
