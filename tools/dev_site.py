"""Servidor local de la web con los datos REALES ya publicados (para desarrollar la interfaz sin tocar el dataset ni esperar al CI).

    .venv/Scripts/python -X utf8 -m tools.dev_site          ->  http://localhost:8765/index.html

Descarga summary/series/points de la web publicada a una carpeta temporal, copia `site/` y sirve. Vuelve a ejecutarlo tras editar
`site/` para refrescar los ficheros (o copia a mano). No modifica nada del repositorio ni del dataset.
"""
import functools
import http.server
import json
import shutil
import socketserver
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = "https://polimaite.github.io/EVChargers/data/"


def main(port: int = 8765):
    d = Path(tempfile.mkdtemp(prefix="ev_dev_"))
    for f in ("index.html", "metodologia.html", "style.css", "app.js", "i18n.js"):
        shutil.copy(ROOT / "site" / f, d / f)
    shutil.copytree(ROOT / "site" / "fonts", d / "fonts")
    (d / "data").mkdir()
    get = lambda f: urllib.request.urlopen(urllib.request.Request(LIVE + f, headers={"User-Agent": "ev-dev-site"}), timeout=60).read()
    summary = get("summary.json")
    (d / "data" / "summary.json").write_bytes(summary)
    files = json.loads(summary).get("files") or {}
    for n in ("series", "points"):  # los ficheros de ESA publicacion (nombre con hash), o los de nombre fijo si aun no los tiene
        f = files.get(n, f"{n}.json")
        (d / "data" / f).write_bytes(get(f))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(d))
    handler.log_message = lambda *a, **k: None
    print(f"Sirviendo {d} en http://localhost:{port}/index.html  (Ctrl+C para parar)")
    with socketserver.TCPServer(("127.0.0.1", port), handler) as srv:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
