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
    assert '"lbl.ooo":"di"' in app and "ring" in app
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
    assert 'aria-live","polite"' in app and 'closest("#toTable")' in app


def test_todos_los_ids_que_usa_app_js_existen_en_index():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'getElementById\("([^"]+)"\)', app)) | set(re.findall(r'lineChart\("(c\d)","(t\d)"', app) and sum(map(list, re.findall(r'lineChart\("(c\d)","(t\d)"', app)), []))
    faltan = {i for i in ids if f'id="{i}"' not in html}
    assert not faltan, faltan


def test_pestanas_accesibles_enlazan_con_paneles_existentes():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    pestanas = re.findall('role="tab" id="tab-([a-z]+)" aria-controls="([a-z]+)"', html)
    assert [p for p, _ in pestanas] == ["resumen", "mapa", "evolucion", "calidad", "datos"]
    for p, c in pestanas:
        assert p == c and f'id="{p}" role="tabpanel" aria-labelledby="tab-{p}"' in html
    assert 'role="tablist"' in html and len(re.findall('<h2 class="sec"', html)) == 5 and 'class="subsec"' in html
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "function showTab" in app and "map.resize()" in app and "hashchange" in app and 'k==="ArrowRight"' in app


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


def test_fuentes_y_licencias_viven_en_la_metodologia_y_el_pie_solo_atribuye():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    met = (SITE / "metodologia.html").read_text(encoding="utf-8")
    js = (SITE / "i18n.js").read_text(encoding="utf-8")
    pie = html[html.index("<footer>"):html.index("</footer>")]
    assert 'id="srcBody"' not in html and 'id="srcBody"' in met and 'id="fuentes"' in met  # la tabla ya no esta en la pagina principal
    assert len(pie) < 1200 and "<table" not in pie and "metodologia.html#fuentes" in pie
    for txt in ("Red Eléctrica de España", "OpenStreetMap", "NDW", "TII", "Fintraffic", "Via Lietuva", "MobiData BW", "BFE", "DGT", "IRVE", "NOBIL"):
        assert txt in pie, txt  # atribuciones obligatorias que se mantienen visibles
    for txt in ("Bundesamt für Energie", "MobiData BW", "Via Lietuva", "Licence Ouverte"):
        assert txt in js, txt


def test_calidad_compacta_una_fila_por_fuente_con_un_cuadro_por_dia():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    assert '"q.h.days"' in app and 'class:"qd q-"' in app and ".qd.q-ok" in css and ".qd.q-bad" in css
    assert "✓" in app and "✕" in app  # el estado no depende solo del color


def _i18n():
    import json
    js = (SITE / "i18n.js").read_text(encoding="utf-8")
    rows = json.loads(re.search("const SRC_ROWS=(.*?);" + chr(10) + "const tt", js, re.S).group(1))
    return js, rows


def test_todas_las_claves_i18n_existen_en_ingles_y_las_de_js_en_los_dos_idiomas():
    js, _ = _i18n()
    claves_html = set()
    for f in ("index.html", "metodologia.html"):
        h = (SITE / f).read_text(encoding="utf-8")
        claves_html |= set(re.findall('data-i18n="([^"]+)"', h))
        for a in re.findall('data-i18n-attr="([^"]+)"', h):
            claves_html |= {p.split("=")[1] for p in a.split(";")}
    for k in claves_html:
        assert f'"{k}":' in js, f"falta la traduccion al ingles de {k}"
    app = (SITE / "app.js").read_text(encoding="utf-8")
    usadas = set(re.findall('tt[(]"([A-Za-z0-9_.]+)"', app)) | set(re.findall('"((?:lbl|pow|t|q[.]h|st|src)[.][A-Za-z0-9_]+)"', app))
    assert len(usadas) > 40
    for k in (u for u in usadas if not u.endswith(".")):  # los prefijos dinamicos ("st."+k) se validan por sus claves completas
        assert js.count(f'"{k}":') >= 2, f"{k} no esta en espanol e ingles"


def test_tabla_de_fuentes_alfabetica_en_cada_idioma_y_con_los_dos_idiomas():
    js, rows = _i18n()
    assert "localeCompare" in js and all(len(r["n"]) == 3 and len(r["s"]) == 3 and len(r["l"]) == 3 for r in rows)
    es = sorted(r["n"][0] for r in rows)
    assert es[0] == "Alemania" and es[-1] == "Suiza"
    en = sorted(r["n"][1] for r in rows)
    assert en[0] == "Austria" and en[-1] == "United Kingdom (partial)"


def test_selector_de_idioma_guarda_la_eleccion_y_cambia_el_atributo_lang():
    js, _ = _i18n()
    assert 'localStorage.setItem("lang"' in js and "document.documentElement.lang=LANG" in js
    for f in ("index.html", "metodologia.html"):
        h = (SITE / f).read_text(encoding="utf-8")
        assert 'id="langBox"' in h and '<script src="i18n.js">' in h


def test_build_versiona_tambien_i18n(tmp_path):
    from core.storage import LocalStorage
    from jobs.build_site import build
    out = tmp_path / "out"
    build(LocalStorage(str(tmp_path / "data")), out)
    for f in ("index.html", "metodologia.html"):
        h = (out / f).read_text(encoding="utf-8")
        m = re.search('src="i18n[.]([0-9a-f]{10})[.]js"', h)
        assert m and (out / f"i18n.{m.group(1)}.js").exists()


def test_frances_completo_y_selector_desplegable():
    import json
    js = (SITE / "i18n.js").read_text(encoding="utf-8")
    m = re.search("const T=" + "[{]es:(.*?),en:(.*?),fr:(.*?)[}];" + chr(10) + "const SRC_ROWS", js, re.S)
    es, en, fr = (json.loads(m.group(i)) for i in (1, 2, 3))
    assert set(en) == set(fr), (set(en) ^ set(fr))   # el frances tiene exactamente las mismas claves que el ingles
    assert all(fr[k].strip() for k in fr) and fr["h1"] != en["h1"] and fr["dow"].count(",") == 6
    _, rows = _i18n()
    assert all(len(r["n"]) == 3 and len(r["s"]) == 3 and len(r["l"]) == 3 for r in rows)
    for f in ("index.html", "metodologia.html"):
        h = (SITE / f).read_text(encoding="utf-8")
        assert 'id="langBox"' in h


def test_selector_de_idioma_con_banderas_svg_y_teclado():
    js = (SITE / "i18n.js").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    for code in ("es", "en", "fr"):
        assert f" {code}:'<svg" in js  # una bandera SVG propia por idioma (los emoji de bandera no se ven en Windows)
    for t in ('role","listbox"', '"aria-haspopup","listbox"', '"aria-expanded"', 'e.key==="Escape"', 'e.key==="ArrowDown"', 'e.key==="Home"'):
        assert t in js, t
    for c in (".langbtn", ".langmenu", ".flag svg"):
        assert c in css


def test_filtros_en_panel_flotante_sobre_el_mapa_y_catalogo_en_una_linea():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert 'id="fBtn"' in html and 'id="fPanel"' in html and 'class="mapui"' in html and "<details" not in html
    assert html.index('id="map"') < html.index('id="fPanel"')  # el panel va superpuesto al mapa
    assert 'id="kpisCat"' in html and "h-cat" not in html and "h-cat" not in app
    assert "kpi.runs" not in app and "fsum()" in app and "function initFPanel" in app


def test_cabecera_compacta_una_sola_barra_con_marca_pestanas_y_controles():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    met = (SITE / "metodologia.html").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    cab = html[html.index("<header"):html.index("</header>")]
    assert 'class="topbar"' in cab and 'role="tablist"' in cab and 'id="langBox"' in cab and 'id="theme"' in cab  # todo en la misma barra
    assert "<h1" not in cab and "titleblock" not in html and 'class="band"' not in html + met  # el titular grande ya no esta en la cabecera
    assert '<div class="stats" id="hero"' in html and ".topbar{position:sticky" in css
    assert "class=\"topbar\"" in met and "<h1" in met
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert 'class:"stat"' in app and 'class:"card"' not in app[app.index("function hero"):app.index("function themeInit")]


def test_grafica_unica_con_selector_de_indicador_y_fuentes_con_trazos_distintos():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    app = (SITE / "app.js").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    assert 'id="evMetric"' in html and 'id="evSeries"' in html and 'id="c2"' not in html and 'id="c3"' not in html
    assert "EV_DASH" in app and "stroke-dasharray" in app  # no depende solo del color
    assert "--c7:" in css and css.count("--c1:") == 3  # paleta categorica en claro y oscuro (dos bloques oscuros)
    assert 'id==="evolucion"&&SUM' in app  # se redibuja al mostrarse (el ancho es 0 con la pestana oculta)


def test_titulo_y_cifras_globales_solo_en_el_resumen_y_h1_siempre_presente():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    resumen = html[html.index('id="resumen"'):html.index('id="mapa"')]
    assert 'class="stats"' in resumen and 'class="title"' in resumen  # solo en la pestana Resumen
    fuera = html[html.index('id="mapa"'):]
    assert 'class="stats"' not in fuera and 'class="title"' not in fuera
    assert '<h1 class="sronly"' in html  # el h1 sigue en el arbol de accesibilidad en todas las pestanas
    assert ".fbadge[hidden]{display:none}" in css


def test_tarjetas_con_quesito_interactivo_y_cifras_y_tabla_ordenable_en_datos():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert "function donut" in app and 'class:"donut"' in app and "fmt.format(cnt)" in app and 'tt("sm.total")' in app  # quesito + puntos totales y cifras absolutas
    for t in ('"pointerenter"', '"pointerdown"', '"pointerleave"', 'ev.pointerType!=="touch"'):
        assert t in app, t  # interactivo con raton y tactil
    assert "function sumTable" in app and 'class:"sumt"' in app and "tSort" in app  # tabla comparativa con numero y % en la pestana Datos
    assert "sm.tip.reve" in app and "operational_only" in app  # REVE: «operativo» nunca se suma a libres
    assert 'class="grid kpis" id="kpis"' in html and ".kpi .sl{" in css and ".sumt{" in css



def test_el_mapa_se_degrada_sin_webgl_y_no_rompe_el_resto_de_la_pagina():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    ini = app[app.index("function initMap"):app.index("function mapFail")]
    assert "try{" in ini and "catch(e){map=null;mapFail(e);return}" in ini  # nunca propaga la excepcion a load()
    assert 'mapDead?tt("map.nogl")' in app and "if(map)map.flyTo" in app


def test_estado_compartible_en_la_url_y_boton_de_enlace():
    app = (SITE / "app.js").read_text(encoding="utf-8")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    js = (SITE / "i18n.js").read_text(encoding="utf-8")
    for t in ("function applyUrlState", "function syncUrl", "function urlView", "history.replaceState", "window.syncUrl=syncUrl", "function shareLink"):
        assert t in app, t
    assert 'id="share"' in html and "new URLSearchParams(location.search).get(\"lang\")" in js and "window.syncUrl" in js
    assert "Number.isFinite" in app and "STATE_KEYS.includes" in app  # los valores de la URL se validan: nunca se fia de ellos


def test_las_series_de_evolucion_tienen_estilos_distintos_para_todas_las_fuentes_en_vivo():
    """2026-12-22: con `% 7` la 8.a fuente (Reino Unido) repetia color y trazo de la 1.a (Paises Bajos)."""
    from jobs.build_site import SOURCES
    js = (SITE / "app.js").read_text(encoding="utf-8")
    dashes = re.search(r"EV_DASH=\[([^\]]*)\]", js).group(1).split(",")
    n = len(dashes)
    assert n >= sum(1 for v in SOURCES.values() if v[2])                      # cabe cada fuente en vivo
    assert f'"--c"+(idx(id)%{n}+1)' in js and f"EV_DASH[idx(id)%{n}]" in js
    for block in (CSS.split("--c1:")[1:]):                                    # claro y los dos bloques oscuros
        assert all(f"--c{i}:" in ("--c1:" + block.split("}")[0]) for i in range(1, n + 1))


def test_colores_de_series_nuevos_con_contraste_3_a_1():
    for surface, block in (("#ffffff", 0), ("#111b2e", 1)):
        line = CSS.split("--c1:")[block + 1].split("}")[0]
        for name in ("c8", "c9", "c10", "c11", "c12", "c13"):
            color = re.search(rf"--{name}:(#[0-9a-f]{{6}});", line).group(1)
            assert _contrast(color, surface) >= 3, (name, color, surface)


def test_dos_series_nunca_comparten_un_color_parecido_y_el_mismo_trazo():
    """M8 (2026-12-30): Francia (c10) y Finlandia (c3) eran casi el mismo verde. Distancia OKLab x100 de c10 a todas las demas."""
    def oklab(h):
        r, g, b = ((c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4) for c in (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))
        x = [(a * r + d * g + e * b) ** (1 / 3) for a, d, e in ((.4122214708, .5363325363, .0514459929), (.2119034982, .6806995451, .1073969566), (.0883024619, .2817188376, .6299787005))]
        return [sum(m * v for m, v in zip(f, x)) for f in ((.2104542553, .7936177850, -.0040720468), (1.9779984951, -2.4285922050, .4505937099), (.0259040371, .7827717662, -.8086757660))]
    for block in CSS.split("--c1:")[1:]:
        col = {int(n): h for n, h in re.findall(r"--c(\d+):(#[0-9a-f]{6});", "--c1:" + block.split("}")[0])}
        assert len(col) == 13
        for n, h in col.items():
            assert n == 10 or 100 * sum((a - b) ** 2 for a, b in zip(oklab(col[10]), oklab(h))) ** .5 >= 15, (n, h)
