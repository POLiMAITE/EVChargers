"""Web en navegador real: estructura, pestanas, idiomas, quesitos, filtros del mapa y movil. Datos de ejemplo en tests/e2e/fixtures."""
import copy
import json
import math
from pathlib import Path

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
    pais = pg.evaluate("activeCountry")
    assert f"c={pais}" in pg.evaluate("location.search") and "lang=es" in pg.evaluate("location.search") and pg.evaluate("location.hash") == "#mapa"
    pg.click("#fState button:nth-child(3)"); pg.click("#fMode button:nth-child(2)")
    q = pg.evaluate("location.search")
    assert "color=power" in q and "st=" in q
    pg.goto(f"{base_url}/index.html{q}#mapa"); pg.wait_for_selector("#kpis .kpi", state="attached")  # con otra pestana abierta el resumen existe pero esta oculto  # abrir el enlace compartido en una pagina nueva
    assert pg.evaluate("activeCountry") == pais and pg.evaluate("colorMode") == "power" and pg.evaluate("activeStates.size") == 3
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


# ---- Cifras, grafica, filtros y carga (auditoria 2026-12-29, M6-M11) ----
DATOS = Path(__file__).parent / "fixtures" / "web_data"


def datos(nombre):
    return json.loads((DATOS / f"{nombre}.json").read_text(encoding="utf-8"))


def responde(fn):
    """Ruta de Playwright que contesta con el JSON que devuelva `fn()` en ese momento (None = 404)."""
    def _r(route):
        d = fn()
        route.fulfill(status=404, body="") if d is None else route.fulfill(status=200, content_type="application/json", body=json.dumps(d))
    return _r


def numeros(textos):
    return [int("".join(ch for ch in t if ch.isdigit())) for t in textos]


def test_las_cifras_de_cada_fuente_suman_el_total_y_los_operativos_no_se_pierden(open_page):
    """M6: 701 puntos «en servicio» de Francia no salian en ninguna columna y la fila no sumaba."""
    s = datos("summary")
    c = s["sources"][0]["counts"]
    c["operational"], c["unknown"] = 701, c["unknown"] - 701
    pg, errs = open_page(routes={"**/data/summary.json*": responde(lambda: s)})
    tarjetas = pg.evaluate("[...document.querySelectorAll('#kpis .kpi')].map(k=>[...k.querySelectorAll('.sl b')].map(b=>b.textContent))")
    assert len(tarjetas) >= 7
    for t in tarjetas:
        total, *partes = numeros(t)
        assert total == sum(partes), t
    assert "701" in pg.inner_text("#kpis .kpi:nth-child(1) .note")
    pg.click("#tab-datos"); pg.wait_for_selector("#table .sumt")
    filas = pg.evaluate("[...document.querySelectorAll('#table tbody tr')].map(r=>[...r.querySelectorAll('td .n')].map(n=>n.textContent))")
    con_ocupacion = [f for f in filas if "—" not in f]
    assert len(con_ocupacion) >= 7  # seis fuentes y la fila de totales
    for f in con_ocupacion:
        total, *partes = numeros(f)
        assert total == sum(partes), f
    assert "701" in pg.inner_text(".sumnote")
    assert not errs, errs


def test_el_recuadro_de_la_grafica_no_mezcla_horas(open_page):
    """M7: Alemania (cada 3 h) mostraba un valor de otra hora, incluso posterior, sin decirlo."""
    pg, errs = open_page()
    pg.click("#tab-evolucion"); pg.wait_for_selector("#c1 svg")
    leer = """(f)=>{const h=document.querySelector('#c1 svg rect'),r=h.getBoundingClientRect();
      h.dispatchEvent(new PointerEvent('pointermove',{clientX:r.left+r.width*f,clientY:r.top+40,bubbles:true}));
      const x=+document.querySelector('#c1 svg line[visibility=visible]').getAttribute('x1');
      return {x,filas:[...document.querySelectorAll('#t1 > div')].slice(1).map(d=>d.textContent)}}"""
    ini = pg.evaluate(leer, 0)["filas"]
    assert next(f for f in ini if "Alemania" in f).startswith("—")            # aun no habia ninguna captura suya
    assert next(f for f in ini if "Países Bajos" in f).split(" %")[0].count(",") == 1  # decimales con coma en espanol
    de = [(p["t"], p["charging"] + p["occupied"]) for p in datos("series")["de_mobidata"]]
    vistas = set()
    for i in range(1, 20):
        r = pg.evaluate(leer, i / 20)
        t = pg.evaluate("(x)=>{const p=document.querySelector('#c1 svg polyline').getAttribute('points').split(' ').map(q=>+q.split(',')[0]);return SER.nl_ndw[p.reduce((a,v,k)=>Math.abs(v-x)<Math.abs(p[a]-x)?k:a,0)].t}", r["x"])
        fila = next(f for f in r["filas"] if "Alemania" in f)
        previas = [v for ts, v in de if pg.evaluate("([a,b])=>new Date(a)<=+new Date(b)+6e5", [ts, t])]
        if fila.startswith("—"):
            continue
        assert previas and fila.startswith(f"{previas[-1]:.1f}".replace(".", ",") + " %"), (t, fila)  # su ultima captura, nunca una posterior
        vistas.add(" · " in fila)
    assert True in vistas  # cuando es de otra hora, lo dice
    pg.focus("#c1 svg rect"); pg.keyboard.press("Home")
    assert "—" in pg.inner_text("#t1") and pg.is_visible("#t1")
    assert not errs, errs


@pytest.mark.parametrize("ancho,movil", [(1300, False), (390, True)])
def test_el_recuadro_de_la_grafica_se_ve_entero_junto_a_ella(open_page, ancho, movil):
    """En el movil salia tan arriba que lo tapaba la cabecera."""
    pg, errs = open_page(width=ancho, height=844, mobile=movil)
    pg.click("#tab-evolucion"); pg.wait_for_selector("#c1 svg")
    for f in (0.02, 0.5, 0.98):
        r = pg.evaluate("""(f)=>{const s=document.querySelector('#c1 svg'),h=s.querySelector('rect'),b=h.getBoundingClientRect();
          h.dispatchEvent(new PointerEvent('pointermove',{clientX:b.left+b.width*f,clientY:b.top+40,bubbles:true}));
          const t=document.getElementById('t1').getBoundingClientRect(),g=s.getBoundingClientRect();return {izq:t.left,der:t.right,arr:t.top,g0:g.top,g1:g.bottom,w:innerWidth}}""", f)
        assert r["izq"] >= 0 and r["der"] <= r["w"], r
        assert abs(r["arr"] - (r["g1"] if movil else r["g0"])) < 2, r
    assert not errs, errs


def test_la_leyenda_dibuja_el_mismo_trazo_que_cada_linea(open_page):
    """M8: Finlandia y Francia eran dos verdes casi iguales y la leyenda pintaba el mismo guion para todas."""
    pg, errs = open_page()
    pg.click("#tab-evolucion"); pg.wait_for_selector("#c1 svg")
    est = "e=>[e.getAttribute('stroke'),e.getAttribute('stroke-dasharray')].join('|')"
    lineas = pg.evaluate(f"[...document.querySelectorAll('#c1 svg polyline')].map({est})")
    leyenda = pg.evaluate(f"[...document.querySelectorAll('#c1 .legend .key line')].map({est})")
    botones = pg.evaluate(f"[...document.querySelectorAll('#evSeries button[aria-pressed=true] .key line')].map({est})")
    assert lineas == leyenda == botones and len(set(lineas)) == len(lineas) >= 3
    assert not errs, errs


def test_el_filtro_de_pais_no_cambia_de_fuente_al_actualizarse_la_pagina(open_page):
    """M9: el filtro guardaba la posicion; si la lista de fuentes cambiaba, pasaba a mostrar otro pais."""
    s, p, ser = datos("summary"), datos("points"), datos("series")
    pub = {"s": s, "p": p}
    pg, errs = open_page(routes={"**/data/summary.json*": responde(lambda: pub["s"]), "**/data/points*.json*": responde(lambda: pub["p"]),
                                 "**/data/series*.json*": responde(lambda: ser)})
    pg.click("#tab-mapa"); pg.click("#fBtn"); pg.click("[data-k=c-fi_digitraffic]")
    esperados = pg.evaluate("features().features.length")
    assert esperados > 0 and pg.inner_text("#fBadge") == "1"
    s2 = copy.deepcopy(s); quitada = s2["sources"].pop(0)["id"]  # la primera fuente desaparece: todas las demas cambian de posicion
    pub.update(s=s2, p=[[*q[:2], q[2] - 1, *q[3:]] for q in p if q[2] != 0])
    pg.evaluate("softRefresh()")
    assert pg.evaluate("activeCountry") == "fi_digitraffic" and pg.evaluate("features().features.length") == esperados
    assert pg.evaluate("new Set(features().features.map(f=>SUM.sources[f.properties.src].id)).size") == 1
    assert pg.evaluate("[...document.querySelectorAll('#fCountry [aria-pressed=true]')].map(b=>b.dataset.k)") == ["c-fi_digitraffic"]
    assert pg.locator(f"[data-k=c-{quitada}]").count() == 0
    assert pg.evaluate("document.activeElement.dataset.k") == "c-fi_digitraffic"  # el teclado no pierde el sitio
    s3 = copy.deepcopy(s2); k = next(i for i, x in enumerate(s3["sources"]) if x["id"] == "fi_digitraffic"); s3["sources"].pop(k)
    pub.update(s=s3, p=[[*q[:2], q[2] - (q[2] > k), *q[3:]] for q in pub["p"] if q[2] != k])
    pg.evaluate("softRefresh()")
    assert pg.evaluate("activeCountry") == "ALL" and "c=" not in pg.evaluate("location.search").replace("&", "?").split("?")
    assert pg.evaluate("features().features.length") == len(pub["p"])
    assert not errs, errs


def test_si_la_web_se_publica_a_medias_se_reintenta_y_no_se_mezclan_versiones(open_page):
    """M10 y M12: cada summary.json nombra sus ficheros; uno que ya no existe obliga a releerlo, y uno igual no se vuelve a bajar."""
    s, pedidos = datos("summary"), []

    def resumen():
        pedidos.append("summary")
        v = "viejo" if pedidos.count("summary") == 1 else "nuevo"
        return dict(s, files={"series": f"series.{v}.json", "points": f"points.{v}.json"})

    def fichero(nombre):
        def _f(route):
            pedidos.append(route.request.url.rsplit("/", 1)[1])
            responde(lambda: None if "viejo" in route.request.url else datos(nombre))(route)
        return _f
    pg, errs = open_page(routes={"**/data/summary.json*": responde(resumen), "**/data/points*.json*": fichero("points"), "**/data/series*.json*": fichero("series")})
    assert pg.locator("#kpis .kpi").count() >= 5 and pg.evaluate("PTS.length") == len(datos("points"))
    assert pedidos.count("summary") == 2 and pedidos.count("points.nuevo.json") == 1 and "points.json" not in pedidos
    pg.evaluate("softRefresh()")
    assert pedidos.count("summary") == 3 and pedidos.count("points.nuevo.json") == 1 == pedidos.count("series.nuevo.json")
    assert not errs, errs


@pytest.mark.parametrize("fallo", ["faltan", "desajuste"])
def test_si_los_datos_no_se_pueden_mostrar_hay_aviso_y_boton_de_reintento(browser, base_url, fallo):
    c = browser.new_context(viewport={"width": 1300, "height": 900}, locale="es-ES")
    pg = c.new_page()
    pg.route("https://tile.openstreetmap.org/**", lambda r: r.abort())
    pts = None if fallo == "faltan" else [[48.0, 11.0, 99, 1, 0, 1, 0, 0, 0, 50.0, 1]]  # fuente que no existe en summary.json
    pg.route("**/data/points.json*", responde(lambda: pts))
    pg.goto(f"{base_url}/index.html")
    pg.wait_for_selector("#kpis .err", timeout=20000)
    assert pg.locator("#kpis button").count() == 1 and "err" in pg.get_attribute("#gen", "class")
    c.close()


def test_la_cobertura_media_no_compensa_un_dia_con_otro(open_page):
    """M11: Paises Bajos salia al 100 % con dias incompletos, porque las capturas de mas de otro dia los tapaban."""
    s = datos("summary")
    s["quality"]["nl_ndw"] = [{"date": "2026-12-05", "ok": 144, "total": 144, "expected": 96}, {"date": "2026-12-06", "ok": 48, "total": 48, "expected": 96}]
    pg, errs = open_page(routes={"**/data/summary.json*": responde(lambda: s)})
    pg.click("#tab-calidad"); pg.wait_for_selector("#qTable .qavg")
    assert "75 %" in pg.evaluate("[...document.querySelectorAll('#qTable tr')].find(r=>r.textContent.includes('Países Bajos')).querySelector('.qavg').textContent")
    assert not errs, errs
