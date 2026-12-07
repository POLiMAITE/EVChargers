"""Accesibilidad de la web PUBLICADA con axe-core (WCAG 2.1 AA + buenas prácticas), en 3 idiomas × escritorio/móvil × 5 pestañas + metodología.

    pip install playwright           (una vez; en local usa el Chrome instalado:  set E2E_CHANNEL=chrome)
    python tools/live_axe.py [URL]   (por defecto https://polimaite.github.io/EVChargers/)

Descarga axe-core a una carpeta temporal la primera vez. Sale con código 1 si hay alguna violación.
"""
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = (sys.argv[1] if len(sys.argv) > 1 else "https://polimaite.github.io/EVChargers/").rstrip("/") + "/"
AXE = Path(tempfile.gettempdir()) / "axe.min.js"
REGLAS = "axe.run(document,{runOnly:['wcag2a','wcag2aa','wcag21aa','best-practice']}).then(r=>r.violations.map(v=>v.id+':'+v.nodes.length))"


def main() -> int:
    if not AXE.exists():
        req = urllib.request.Request("https://unpkg.com/axe-core@4.10.2/axe.min.js", headers={"User-Agent": "ev-axe"})
        AXE.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    total = 0
    with sync_playwright() as p:
        b = p.chromium.launch(channel=os.getenv("E2E_CHANNEL") or None, args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--ignore-gpu-blocklist"])
        for lang, loc in (("es", "es-ES"), ("en", "en-GB"), ("fr", "fr-FR")):
            for nombre, vp, movil in (("escritorio", {"width": 1300, "height": 900}, False), ("móvil", {"width": 390, "height": 844}, True)):
                c = b.new_context(viewport=vp, is_mobile=movil, locale=loc, bypass_csp=True)  # bypass_csp: la CSP de la web impide inyectar axe
                pg, errs, malas = c.new_page(), [], []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(URL + f"?lang={lang}")
                pg.wait_for_selector("#kpis .kpi", state="attached", timeout=60000)
                pg.wait_for_timeout(2500)
                pg.add_script_tag(path=str(AXE))
                for t in ("resumen", "mapa", "evolucion", "calidad", "datos"):
                    pg.click(f"#tab-{t}")
                    pg.wait_for_timeout(400)
                    v = pg.evaluate(REGLAS)
                    malas += [f"{t}:{x}" for x in v]
                desborde = pg.evaluate("document.documentElement.scrollWidth>innerWidth")
                pg.goto(URL + f"metodologia.html?lang={lang}")
                pg.wait_for_timeout(1500)
                pg.add_script_tag(path=str(AXE))
                malas += [f"metodologia:{x}" for x in pg.evaluate(REGLAS)]
                print(f"{lang} {nombre}: {'OK' if not malas else malas} | desborde horizontal: {desborde} | errores JS: {errs[:2] or 'ninguno'}")
                total += len(malas) + int(desborde) + len(errs)
                c.close()
        b.close()
    print("TOTAL de problemas:", total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
