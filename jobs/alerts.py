"""Alertas de datos: abre UN issue de GitHub cuando alguna fuente en vivo lleva demasiado sin captura correcta y lo cierra solo cuando se recupera.

    python -m jobs.alerts site_out/data/summary.json        (en site.yml; usa GITHUB_TOKEN y GITHUB_REPOSITORY)

Un issue (etiqueta `alerta-datos`) en vez de un correo por ejecucion fallida: se actualiza el cuerpo, solo se comenta cuando cambia el conjunto de
fuentes afectadas y se cierra al recuperarse. Umbral: max(4 h, 4 ciclos nominales), mas holgado que `check_stale` (3 h) para no abrir y cerrar
issues por los saltos habituales del cron de GitHub. Sin token (en local) solo imprime lo que haria.
"""
import hashlib
import json
import os
import sys

import httpx

from core.redact import sanitize_markdown_cell

LABEL = "alerta-datos"
MARK = "<!-- ev-alerta-datos:"
MAX_STALE_MIN = 240


def find_problems(summary: dict) -> list[dict]:
    out = []
    for e in summary.get("sources", []) + summary.get("watched", []):  # watched: se capturan pero no se publican
        if not e.get("live"):
            continue
        m, cad = e.get("stale_minutes"), e.get("cadence_min", 15)
        limit = max(MAX_STALE_MIN, 4 * cad)
        if m is None or m > limit:
            out.append(dict(id=e["id"], name=e["name"], minutes=m, error=e.get("last_error"),
                            runs=f"{e.get('runs_ok_24h')}/{e.get('runs_24h')}"))
            continue  # con la fuente entera caida, sus operadores no anaden informacion
        for f in e.get("feeds_down") or []:  # la fuente captura, pero uno de sus operadores no responde
            if f["minutes"] is None or f["minutes"] > limit:
                out.append(dict(id=f"{e['id']}:{f['id']}", name=f"{e['name']}: {f['name']}", minutes=f["minutes"], runs="—",
                                error="el operador no responde; sus puntos figuran como desconocidos"))
    for src, err in (summary.get("build_errors") or {}).items():  # fuente omitida de la web por datos corruptos
        out.append(dict(id=src, name=src, minutes=None, error="web: " + str(err), runs="—"))
    return out


def render(problems: list[dict], generated: str | None) -> tuple[str, str]:
    """-> (titulo, cuerpo). El cuerpo lleva una marca con el conjunto de fuentes para saber si cambia."""
    key = hashlib.sha1(",".join(sorted(p["id"] for p in problems)).encode()).hexdigest()[:10]
    rows = "\n".join(
        f"| {p['name']} | {'sin captura correcta reciente' if p['minutes'] is None else str(round(p['minutes'] / 60, 1)) + ' h sin captura'} "
        f"| {p['runs']} | {(sanitize_markdown_cell(p['error']) or '—')[:160]} |" for p in problems)
    body = (f"{MARK}{key} -->\nFuentes en vivo sin captura correcta reciente (umbral: max(4 h, 4 ciclos)).\n\n"
            f"| Fuente | Situación | Capturas OK 24 h | Último error |\n|---|---|---|---|\n{rows}\n\n"
            f"Datos de la web generada el {generated or '—'}. Este issue se actualiza solo y se cierra cuando todas se recuperan. "
            f"Dónde mirar: Actions → el workflow de la fuente; `ingestion_runs` en el dataset; `docs/EXTERNAL_TRIGGER.md` si el cron de GitHub se salta ejecuciones.")
    return f"⚠️ Alerta de datos: {len(problems)} fuente(s) sin captura reciente", body


class GitHub:
    def __init__(self, repo, token):
        self.c = httpx.Client(base_url=f"https://api.github.com/repos/{repo}", timeout=30,
                              headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "ev-charging-alerts"})

    def call(self, method, path, *, allow_422: bool = False, **kw):
        r = self.c.request(method, path, **kw)
        if r.status_code >= 400 and not (allow_422 and r.status_code == 422):
            r.raise_for_status()
        return r.json() if r.content else None


def sync(gh, problems, generated):
    """Crea, actualiza o cierra el issue. Devuelve 'creado' | 'actualizado' | 'cerrado' | 'sin cambios' | 'ok'."""
    abiertos = gh.call("GET", "/issues", params={"state": "open", "labels": LABEL, "per_page": 5}) or []
    abierto = abiertos[0] if abiertos else None
    if not problems:
        if not abierto:
            return "ok"
        gh.call("POST", f"/issues/{abierto['number']}/comments", json={"body": "✅ Todas las fuentes en vivo se han recuperado. Se cierra la alerta."})
        gh.call("PATCH", f"/issues/{abierto['number']}", json={"state": "closed", "state_reason": "completed"})
        return "cerrado"
    title, body = render(problems, generated)
    if not abierto:
        gh.call("POST", "/labels", allow_422=True, json={"name": LABEL, "color": "d73a4a", "description": "Fuentes de datos sin captura reciente"})  # 422 si ya existe
        gh.call("POST", "/issues", json={"title": title, "body": body, "labels": [LABEL]})
        return "creado"
    if abierto.get("body") == body and abierto.get("title") == title:
        return "sin cambios"
    antes = (abierto.get("body") or "").split(MARK)[-1][:10] if MARK in (abierto.get("body") or "") else None
    nuevo = body.split(MARK)[-1][:10]
    gh.call("PATCH", f"/issues/{abierto['number']}", json={"title": title, "body": body})
    if antes != nuevo:  # cambia el conjunto de fuentes afectadas: un comentario avisa (y GitHub notifica)
        gh.call("POST", f"/issues/{abierto['number']}/comments", json={"body": "El conjunto de fuentes afectadas ha cambiado: " + ", ".join(p["name"] for p in problems)})
    return "actualizado"


def sync_build_failed(gh, run_url: str = ""):
    """Abre o actualiza el issue de alerta cuando falla la construccion o subida de la web (sin depender de summary.json ni HF)."""
    abiertos = gh.call("GET", "/issues", params={"state": "open", "labels": LABEL, "per_page": 5}) or []
    abierto = abiertos[0] if abiertos else None
    title = "⚠️ Alerta de datos: fallo en la publicación de la web (publish-site)"
    enlace = f"\n\nEjecución fallida: {run_url}" if run_url else ""
    body = (f"{MARK}build-fail -->\nEl workflow `publish-site` falló antes de completar la generación o subida del sitio.{enlace}\n\n"
            f"Este aviso no requiere acceso a Hugging Face y se cerrará automáticamente cuando vuelva a publicarse una web con todas las fuentes sanas.")
    if not abierto:
        gh.call("POST", "/labels", allow_422=True, json={"name": LABEL, "color": "d73a4a", "description": "Fuentes de datos sin captura reciente"})
        gh.call("POST", "/issues", json={"title": title, "body": body, "labels": [LABEL]})
        return "creado"
    if abierto.get("body") == body and abierto.get("title") == title:
        return "sin cambios"
    antes = (abierto.get("body") or "").split(MARK)[-1][:10] if MARK in (abierto.get("body") or "") else None
    gh.call("PATCH", f"/issues/{abierto['number']}", json={"title": title, "body": body})
    if antes != "build-fail":
        gh.call("POST", f"/issues/{abierto['number']}/comments", json={"body": f"Fallo en la publicación de la web (`publish-site`).{enlace}"})
    return "actualizado"


def main(path: str | None = None, *, build_failed: bool = False, run_url: str = "") -> int:
    repo, token = os.getenv("GITHUB_REPOSITORY"), os.getenv("GITHUB_TOKEN")
    if build_failed:
        if not (repo and token):
            print(f"[alerts] sin GITHUB_TOKEN/GITHUB_REPOSITORY: build-failed solo se muestra ({run_url or 'sin url'})")
            return 0
        print("[alerts] issue (build-failed):", sync_build_failed(GitHub(repo, token), run_url))
        return 0
    if not path:
        raise ValueError("falta ruta a summary.json (o --build-failed)")
    summary = json.load(open(path, encoding="utf-8"))
    problems = find_problems(summary)
    print(f"[alerts] {len(problems)} fuente(s) con problemas:", [p["name"] for p in problems])
    if not (repo and token):
        print("[alerts] sin GITHUB_TOKEN/GITHUB_REPOSITORY: solo se muestra (no se toca ningun issue)")
        if problems:
            print(render(problems, summary.get("generated_utc"))[1])
        return 0
    print("[alerts] issue:", sync(GitHub(repo, token), problems, summary.get("generated_utc")))
    return 0


def _cli(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("summary", nargs="?")
    ap.add_argument("--build-failed", action="store_true")
    ap.add_argument("--run-url", default="")
    a = ap.parse_args(argv)
    return main(a.summary, build_failed=a.build_failed, run_url=a.run_url)


if __name__ == "__main__":
    sys.exit(_cli())
