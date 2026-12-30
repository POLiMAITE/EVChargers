"""Pruebas de navegador real (Playwright + Chromium) sobre la web con datos de ejemplo (tests/e2e/fixtures). Se omiten si Playwright no esta
instalado. En CI: pip install playwright && playwright install --with-deps chromium."""
import functools
import os
import http.server
import shutil
import socketserver
import threading
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: pruebas de navegador real")


@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    d = tmp_path_factory.mktemp("web")
    for f in ("index.html", "metodologia.html", "style.css", "app.js", "i18n.js"):
        shutil.copy(ROOT / "site" / f, d / f)
    shutil.copytree(ROOT / "site" / "fonts", d / "fonts")
    shutil.copytree(Path(__file__).parent / "fixtures" / "web_data", d / "data")  # no se llama "data": .gitignore ignora esas carpetas
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(d))
    handler.log_message = lambda *a, **k: None
    srv = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(channel=os.getenv("E2E_CHANNEL") or None, args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist"])
        yield b
        b.close()


@pytest.fixture
def open_page(browser, base_url):
    """Abre la web (por defecto escritorio, espanol) y devuelve (pagina, errores_de_pagina)."""
    ctxs = []

    def _open(path="index.html", width=1300, height=900, mobile=False, lang="es-ES", permissions=None, routes=None):
        c = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile, locale=lang, permissions=permissions)
        ctxs.append(c)
        pg, errs = c.new_page(), []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.route("https://tile.openstreetmap.org/**", lambda r: r.abort())  # sin teselas: las pruebas no dependen del mapa de fondo
        for patron, fn in (routes or {}).items():  # respuestas a medida (p. ej. otra publicacion de los datos)
            pg.route(patron, fn)
        pg.goto(f"{base_url}/{path}")
        if path == "index.html":
            pg.wait_for_selector("#kpis .kpi", timeout=20000)
        return pg, errs

    yield _open
    for c in ctxs:
        c.close()
