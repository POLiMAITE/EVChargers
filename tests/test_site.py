"""Integridad estatica de la web: CSP, sin scripts en linea, recursos propios, colores de estado accesibles."""
import re
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
IDX = (SITE / "index.html").read_text(encoding="utf-8")
CSS = (SITE / "style.css").read_text(encoding="utf-8")


def _lum(h):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    f = lambda c: c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + .05) / (min(la, lb) + .05)


def test_csp_sin_scripts_en_linea_y_sin_terceros_de_fuentes():
    m = re.search(r'Content-Security-Policy" content="([^"]+)"', IDX)
    assert m and "script-src 'self' https://unpkg.com" in m.group(1)
    assert "script-src 'self' 'unsafe-inline'" not in m.group(1)
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", IDX), "hay un <script> en linea"
    assert "fonts.googleapis.com" not in IDX and "fonts.googleapis.com" not in CSS
    assert not re.search(r"\son(click|load|error)=", IDX)


def test_recursos_locales_existen():
    for ref in re.findall(r'(?:src|href)="((?:app\.js|style\.css|metodologia\.html|fonts/[^"]+))"', IDX):
        assert (SITE / ref).exists(), ref
    for f in re.findall(r"url\((fonts/[^)]+)\)", CSS):
        assert (SITE / f).exists(), f


def test_colores_de_estado_con_contraste_minimo_3_a_1_en_ambos_temas():
    def tokens(block):
        return {k: v for k, v in re.findall(r"--(good|busy|bad):(#[0-9a-fA-F]{6})", block)}
    light = tokens(CSS[CSS.index(":root{"):CSS.index("@media")])
    dark = tokens(CSS[CSS.index("@media"):])
    assert set(light) == set(dark) == {"good", "busy", "bad"}
    for name, col in light.items():
        assert _contrast(col, "#ffffff") >= 3, f"claro {name} {col}"
    for name, col in dark.items():
        assert _contrast(col, "#111b2e") >= 3, f"oscuro {name} {col}"


def test_metodologia_no_dice_que_reve_esta_en_preparacion():
    met = (SITE / "metodologia.html").read_text(encoding="utf-8")
    assert "en preparación" not in met and "OPERATIONAL" in met


def test_formas_distintas_por_estado_ademas_del_color():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    for clase in (".dot.sq", ".dot.di", ".dot.ring"):
        assert clase in CSS
    assert '"Fuera de servicio":"di"' in app and "ring" in app
    assert '"circle-opacity"' in app  # anillo hueco de «sin datos» tambien en el mapa


def test_build_versiona_los_recursos_y_copia_app_fuentes(tmp_path):
    from core.storage import LocalStorage
    from jobs.build_site import build
    out = tmp_path / "out"
    build(LocalStorage(str(tmp_path / "data")), out)
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert re.search(r'src="app\.[0-9a-f]{10}\.js"', idx) and re.search(r'href="style\.[0-9a-f]{10}\.css"', idx)
    assert (out / "app.js").exists() and (out / "fonts" / "sora-latin.woff2").exists()
    assert re.search(r'href="style\.[0-9a-f]{10}\.css"', (out / "metodologia.html").read_text(encoding="utf-8"))


def test_el_tooltip_de_las_graficas_se_anuncia_y_no_falla_si_falta_un_elemento():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert 'aria-live","polite"' in app and 'getElementById("toTable")?.addEventListener' in app


def test_todos_los_ids_que_usa_app_js_existen_en_index():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'getElementById\("([^"]+)"\)', app)) | set(re.findall(r'lineChart\("(c\d)","(t\d)"', app) and sum(map(list, re.findall(r'lineChart\("(c\d)","(t\d)"', app)), []))
    faltan = {i for i in ids if f'id="{i}"' not in html}
    assert not faltan, faltan


def test_indice_de_apartados_enlaza_con_secciones_existentes():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    toc = re.findall(r'<a href="#([a-z]+)"><span class="num">\d</span>', html)
    assert len(toc) == 6
    for t in toc:
        assert f'<section class="block" id="{t}"' in html
    assert len(re.findall(r'<h2 class="sec"', html)) == 6 and 'class="subsec"' in html


def test_la_rejilla_principal_no_desborda_en_movil():
    css = CSS
    assert "grid-template-columns:minmax(0,1fr)" in css and ".grid>*,.card,.block{min-width:0}" in css


def test_el_mapa_dibuja_el_numero_de_los_grupos_y_se_puede_navegar_por_todo_el_mundo():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "styleimagemissing" in app and '"icon-image":["concat","cl-"' in app
    assert "maxBounds" not in app  # el usuario quiere poder recorrer todo el planeta


def test_buscador_de_ciudades_es_local_y_sin_servicios_externos():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'id="q"' in html and 'list="cities"' in html and "const CITIES=" in app
    assert "nominatim" not in app.lower() and "geocod" not in html.lower().replace("geocodificacion externo", "")


def test_contraste_de_los_numeros_de_apartado_usa_el_color_de_enlace():
    assert ".sec .num,.subsec .num{color:var(--link)" in CSS


def test_pie_con_tabla_de_fuentes_y_atribuciones_obligatorias():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    pie = html[html.index("<footer>"):]
    for txt in ("OpenStreetMap", "Red Eléctrica de España", "Bundesamt für Energie", "MobiData BW", "NDW", "TII", "Fintraffic", "Via Lietuva", "DGT", "IRVE"):
        assert txt in pie, txt
