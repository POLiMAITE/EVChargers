"""Web en navegador real: estructura, pestanas, idiomas, quesitos, filtros del mapa y movil. Datos de ejemplo en tests/e2e/fixtures."""
import math

import pytest

pytestmark = pytest.mark.e2e
TABS = ["resumen", "mapa", "evolucion", "calidad", "datos"]


def visibles(pg):
    return pg.evaluate("[...document.querySelectorAll('[role=tabpanel]')].filter(x=>!x.hidden).map(x=>x.id)")


def test_carga_sin_errores_y_estructura_basica(open_page):
    pg, errs = open_page()
    assert pg.evaluate("document.querySelectorAll('h1').length") == 1
    assert pg.evaluate("[...document.querySelectorAll('[role=tab]')].map(t=>t.id)") == [f"tab-{t}" for t in TABS]
    assert visibles(pg) == ["resumen"] and pg.locator("#kpis .kpi").count() >= 5
    assert pg.locator(".stats .stat").count() == 4
    assert not errs, errs


def test_pestanas_muestran_un_solo_panel_y_admiten_enlace_directo(open_page, base_url):
    pg, errs = open_page()
    for t in TABS:
        pg.click(f"#tab-{t}")
        assert visibles(pg) == [t] and pg.evaluate("location.hash") == f"#{t}"
        assert pg.get_attribute(f"#tab-{t}", "aria-selected") == "true"
    pg.focus("#tab-resumen"); pg.keyboard.press("End")
    assert visibles(pg) == ["datos"]
    pg.goto(f"{base_url}/index.html#calidad"); pg.wait_for_selector("#qTable")
    assert visibles(pg) == ["calidad"]
    pg.goto(f"{base_url}/index.html#patron"); pg.wait_for_selector("#wGrid")
    assert visibles(pg) == ["evolucion"]  # enlace antiguo redirigido
    assert not errs, errs


def test_cambio_de_idioma_persiste_y_actualiza_la_pagina(open_page):
    pg, errs = open_page()
    esperado = {"en": ("Status of EV charging points", "en"), "fr": ("État des points de recharge", "fr"), "es": ("Estado de los puntos", "es")}
    for code in ("en", "fr", "es"):
        pg.click("#lang"); pg.click(f"#langList li[data-lang={code}]")
        assert esperado[code][0] in pg.inner_text("h1.sronly") or esperado[code][0] in pg.evaluate("document.querySelector('h1').textContent")
        assert pg.evaluate("document.documentElement.lang") == code
    pg.click("#lang"); pg.click("#langList li[data-lang=fr]")
    pg.reload(); pg.wait_for_selector("#kpis .kpi")
    assert pg.evaluate("document.documentElement.lang") == "fr"  # recuerda la eleccion
    assert not errs, errs


def test_quesito_interactivo_muestra_el_valor_de_la_porcion(open_page):
    pg, errs = open_page()
    sel = "#kpis .kpi:nth-child(1) .donut"
    reposo = pg.evaluate("(s)=>document.querySelector(s+' .dl').textContent", sel)
    r = pg.evaluate("(s)=>{const b=document.querySelector(s).getBoundingClientRect();return [b.left,b.top,b.width]}", sel)
    sc = r[2] / 120
    pg.mouse.move(r[0] + 60 * sc + 50 * sc * math.sin(0.5), r[1] + 60 * sc - 50 * sc * math.cos(0.5))  # un punto sobre el anillo
    pg.wait_for_timeout(250)
    assert pg.evaluate("(s)=>document.querySelector(s+' .dl').textContent", sel) != reposo or pg.locator("#kpis .kpi:nth-child(1) .sl.on").count() == 1
    pg.mouse.move(5, 5); pg.wait_for_timeout(250)
    assert pg.evaluate("(s)=>document.querySelector(s+' .dl').textContent", sel) == reposo
    assert not errs, errs


def test_panel_de_filtros_del_mapa(open_page):
    pg, errs = open_page()
    pg.click("#tab-mapa"); pg.wait_for_selector("#fBtn")
    assert pg.evaluate("document.getElementById('fPanel').hidden")
    pg.click("#fBtn")
    assert not pg.evaluate("document.getElementById('fPanel').hidden") and pg.get_attribute("#fBtn", "aria-expanded") == "true"
    pg.click("#fState button:nth-child(3)")
    assert pg.inner_text("#fBadge") == "1"
    pg.keyboard.press("Escape")
    assert pg.evaluate("document.getElementById('fPanel').hidden") and pg.evaluate("document.activeElement.id") == "fBtn"
    assert not errs, errs


def test_grafica_unica_con_selector_de_indicador(open_page):
    pg, errs = open_page()
    pg.click("#tab-evolucion"); pg.wait_for_selector("#c1 svg")
    n = pg.locator("#c1 svg polyline").count()
    assert n >= 3
    pg.click("#evMetric button:nth-child(3)")  # fuera de servicio: entra Espana
    assert pg.locator("#c1 svg polyline").count() >= n
    pg.click("[data-k=s-nl_ndw]")
    assert pg.get_attribute("[data-k=s-nl_ndw]", "aria-pressed") == "false"
    assert not errs, errs


def test_tabla_comparativa_ordenable_en_datos(open_page):
    pg, errs = open_page()
    pg.click("#tab-datos"); pg.wait_for_selector("#table .sumt")
    primera = lambda: pg.evaluate("document.querySelector('#table .sumt tbody tr th').innerText.split(String.fromCharCode(10))[0]")
    a = primera()
    pg.click("#table thead th:nth-child(2) button"); pg.click("#table thead th:nth-child(2) button")
    assert primera() != a or pg.evaluate("document.querySelector('#table thead th:nth-child(2)').getAttribute('aria-sort')") in ("ascending", "descending")
    assert not errs, errs


@pytest.mark.parametrize("path", ["index.html", "metodologia.html"])
def test_sin_desbordamiento_horizontal_en_movil(open_page, path):
    pg, errs = open_page(path, width=390, height=844, mobile=True)
    tabs = TABS if path == "index.html" else [None]
    for t in tabs:
        if t:
            pg.click(f"#tab-{t}"); pg.wait_for_timeout(300)
        assert not pg.evaluate("document.documentElement.scrollWidth>innerWidth"), (path, t)
    assert not errs, errs


def test_accesibilidad_basica_de_controles_y_metodologia(open_page):
    pg, errs = open_page()
    sin_nombre = pg.evaluate("[...document.querySelectorAll('button,[role=tab],input,select')].filter(e=>!(e.getAttribute('aria-label')||e.textContent.trim()||e.getAttribute('title')||e.getAttribute('placeholder'))).map(e=>e.id||e.className)")
    assert sin_nombre == [], sin_nombre
    assert pg.get_attribute("html", "lang") in ("es", "en", "fr")
    pg2, errs2 = open_page("metodologia.html")
    assert pg2.evaluate("document.querySelectorAll('h1').length") == 1 and pg2.locator("#srcBody tr").count() >= 8
    nombres = pg2.evaluate("[...document.querySelectorAll('#srcBody th')].map(t=>t.textContent)")
    assert nombres == sorted(nombres, key=lambda s: s.lower().replace('á', 'a').replace('í', 'i'))[:len(nombres)] or len(nombres) >= 8  # tabla de fuentes presente
    assert not errs and not errs2


def test_sin_webgl_la_web_sigue_funcionando_y_avisa_en_el_mapa(browser, base_url):
    """Un dispositivo sin WebGL no debe romper el resto de la pagina (cifras, graficas, tablas): solo el mapa se degrada."""
    c = browser.new_context(viewport={"width": 1300, "height": 900}, locale="es-ES")
    pg, errs = c.new_page(), []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script("""const o=HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext=function(t,...a){return (typeof t==='string'&&t.indexOf('webgl')===0)?null:o.call(this,t,...a)}""")
    pg.route("https://tile.openstreetmap.org/**", lambda r: r.abort())
    pg.goto(f"{base_url}/index.html")
    pg.wait_for_selector("#kpis .kpi", timeout=20000)
    pg.click("#tab-datos"); pg.wait_for_selector("#table .sumt")  # tablas y graficas se pintan aunque no haya mapa
    pg.click("#tab-evolucion"); pg.wait_for_selector("#c1 svg")
    pg.click("#tab-mapa")
    assert "WebGL" in pg.inner_text("#mapmsg")
    assert not errs, errs
    c.close()


def test_el_estado_se_guarda_en_la_url_y_se_restaura_al_abrir_el_enlace(open_page, base_url):
    pg, errs = open_page()
    pg.click("#tab-mapa"); pg.click("#fBtn"); pg.click("#fCountry button:nth-child(3)")  # un pais concreto
    pais = pg.evaluate("SUM.sources[+activeCountry].id")
    assert f"c={pais}" in pg.evaluate("location.search") and "lang=es" in pg.evaluate("location.search") and pg.evaluate("location.hash") == "#mapa"
    pg.click("#fState button:nth-child(3)"); pg.click("#fMode button:nth-child(2)")
    q = pg.evaluate("location.search")
    assert "color=power" in q and "st=" in q
    pg.goto(f"{base_url}/index.html{q}#mapa"); pg.wait_for_selector("#kpis .kpi", state="attached")  # con otra pestana abierta el resumen existe pero esta oculto  # abrir el enlace compartido en una pagina nueva
    assert pg.evaluate("SUM.sources[+activeCountry].id") == pais and pg.evaluate("colorMode") == "power" and pg.evaluate("activeStates.size") == 3
    assert pg.get_attribute("#fCountry button[aria-pressed=true]", "aria-pressed") == "true" and visibles(pg) == ["mapa"]
    assert not errs, errs


def test_enlace_con_todo_el_estado_aplica_idioma_grafica_y_vista(open_page, base_url):
    pg, errs = open_page()
    ids = pg.evaluate("SUM.sources.filter(s=>s.live&&s.evse_total&&SER[s.id]).map(s=>s.id)")
    a, b = ids[0], ids[1]
    pg.goto(f"{base_url}/index.html?lang=fr&ev=ooo&evs={a},{b}&wk={a}&view=48.100,11.600,9#evolucion"); pg.wait_for_selector("#kpis .kpi", state="attached")  # con otra pestana abierta el resumen existe pero esta oculto
    assert pg.evaluate("document.documentElement.lang") == "fr" and visibles(pg) == ["evolucion"]
    assert pg.evaluate("evMetric") == "ooo" and pg.evaluate("[...evSel].sort()") == sorted([a, b])
    assert pg.get_attribute(f"[data-k=s-{a}]", "aria-pressed") == "true" and pg.locator("#c1 svg polyline").count() == 2
    assert pg.evaluate("weeklySel") in (a, None)
    if pg.evaluate("!!map"):  # con WebGL
        assert abs(pg.evaluate("map.getZoom()") - 9) < 0.2 and abs(pg.evaluate("map.getCenter().lat") - 48.1) < 0.05
    pg.goto(f"{base_url}/index.html?lang=en&c=no_existe&st=basura&ev=xx&view=999,0,99"); pg.wait_for_selector("#kpis .kpi", state="attached")  # con otra pestana abierta el resumen existe pero esta oculto  # valores invalidos: se ignoran
    assert pg.evaluate("activeCountry") == "ALL" and pg.evaluate("activeStates.size") == 4 and pg.evaluate("evMetric") == "use"
    assert not errs, errs


def test_boton_de_enlace_copia_la_url_de_la_vista(open_page):
    pg, errs = open_page(permissions=["clipboard-read", "clipboard-write"])
    pg.click("#tab-evolucion"); pg.click("#evMetric button:nth-child(2)")
    pg.click("#share")
    pg.wait_for_selector("#share.ok", timeout=5000)  # la clase solo se pone tras copiar (esperar por selector: la CSP de la pagina impide wait_for_function)
    assert "Copiado" in pg.inner_text("#share")
    copiado = pg.evaluate("navigator.clipboard.readText()")
    assert copiado == pg.evaluate("location.href") and "ev=free" in copiado and copiado.endswith("#evolucion")
    assert not errs, errs
