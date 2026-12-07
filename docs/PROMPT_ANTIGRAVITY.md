# Prompt de arranque para Antigravity (copiar y pegar tal cual)

> Uso: abre la carpeta local del repositorio como espacio de trabajo en Antigravity y pega el bloque
> de abajo como primer mensaje al agente principal (o al gestor de agentes). Todo lo que necesita está en los ficheros que cita; el prompt solo
> da el contexto mínimo, las reglas y la forma de coordinarse.

---

```text
Eres parte del equipo técnico de un proyecto de investigación. Trabaja en ESPAÑOL (con todos los acentos), de forma concisa y honesta: di siempre qué
has verificado de verdad y qué no.

# QUÉ ES EL PROYECTO
Datalogger autónomo del estado de los puntos de recarga de coches eléctricos en Europa (datos abiertos de cada país), con web pública (GitHub Pages)
y una base de datos histórica privada (Hugging Face). Fin último: un estudio académico publicable CON LOS DATOS OBTENIDOS (no con el software).
Autores y titulares: Pol Mestrich Palau y Maria Teresa Sellart Garcia. Repositorio: github.com/POLiMAITE/EVChargers (público, SIN licencia: todos los
derechos reservados). Web: https://polimaite.github.io/EVChargers/ (es/en/fr).

# LEE ESTO ANTES DE TOCAR NADA (en este orden)
1. AGENTS.md  (reglas obligatorias)
2. docs/HANDOFF.md  (arquitectura, workflows, fuentes, web, decisiones, trampas, estado, pendientes con dueño)
3. GUIDE.md  (guía viva) y DATA_DICTIONARY.md  (esquema de datos)
4. docs/COUNTRIES.md, docs/UK_OPERATORS.md, docs/KOREA_SETUP.md  (fuentes), docs/CHANGELOG.md  (historial)

# CÓMO ESTÁ HECHO (resumen; el detalle está en HANDOFF)
- Python 3.12 (entorno en .venv). connectors/<fuente>/ = un conector aislado por fuente; core/ = http, storage, CDC (solo cambios + keyframe diario), esquemas;
  jobs/ = capturas, compactación, perfiles, generación de la web, alertas.
- La "producción" son los workflows de GitHub Actions (.github/workflows). El cron de GitHub es poco fiable, así que cada ejecución hace varias capturas.
- Web estática en site/ (index.html, app.js, i18n.js, style.css): 5 pestañas, 3 idiomas, estado compartible en la URL, accesibilidad WCAG 2.1 AA.
- Calidad: pytest (unitarios + tests/e2e con Playwright) y CI en GitHub. tools/health.py (salud de la captura), tools/dev_site.py (web local con datos
  reales), tools/live_axe.py (accesibilidad de la web publicada).

# REGLAS INNEGOCIABLES
1. NUNCA secretos en el repo, en logs ni en mensajes (ni siquiera parciales largos). Viven en .env (ignorado) y en los secretos de GitHub.
2. NO cambies la visibilidad ni la licencia del repositorio, NO compartas datos ni código fuera de lo ya público, NO fusiones PR de terceros
   (hay 5 de Dependabot abiertos) y NO toques la segunda cuenta de gh (la cuenta personal del propietario) sin que el propietario lo pida. Con `gh`, la cuenta activa debe
   ser POLiMAITE.
3. Con credenciales reales en .env, jobs.run ESCRIBE EN EL DATASET REAL: para probar usa LOCAL_ONLY=1 y DATA_DIR=./data.
4. Rigor científico: nada de inventar datos; conserva status_raw; un código no mapeado es UNKNOWN; lo estimado se marca como estimación.
5. Respeta límites y licencias de cada fuente. REVE (Red Eléctrica): clave personal, sin uso comercial, límites de uso; ante un 429 NO se reintenta ni
   se cambia de clave. No sondees APIs en bucle (los WAF bloquean: char.gy ya lo hizo).
6. No pases el repositorio a privado: pararía la captura (límite de minutos de Actions) y la web. Eso es una decisión del propietario con migración previa.
7. Cada cambio: tests, entrada en docs/CHANGELOG.md y GUIDE.md/DATA_DICTIONARY.md si procede. Cambios pequeños, un push a main cada vez, y ESPERAR al CI en
   verde (`gh run list --workflow ci`). La rama no admite force-push.
8. Entorno: Windows 11 SIN permisos de administrador. La terminal es Git Bash: las barras invertidas dobles se colapsan y los heredocs largos se rompen;
   para escribir ficheros usa la herramienta de escritura de ficheros. Usa `python -X utf8`. Herramientas portables en ~/bin, en la carpeta de usuario (gh, duckdb, jq, ruff, uv).

# PRIMEROS PASOS (haz esto y NO cambies nada todavía)
1. Lee los ficheros de arriba. 2. Ejecuta: `LOCAL_ONLY=1 .venv/Scripts/python -m pytest -q tests` (esperado: todo en verde) y `.venv/Scripts/python -X utf8 -m tools.health`
   (salud de las capturas de las últimas 24 h; solo lee). 3. Comprueba `gh auth status` (activa: POLiMAITE) y `gh run list --limit 5`.
4. Respóndeme con (a) un resumen de 10 líneas de lo que has entendido (objetivo, arquitectura, qué es producción, qué no puedes hacer sin mi permiso) y
   (b) los 5 riesgos que ves, antes de proponer ningún cambio.

# COORDINACIÓN ENTRE AGENTES (si trabajáis en paralelo)
Carriles con dueños de ficheros distintos para evitar conflictos:
- DATOS Y CONECTORES: connectors/, core/, jobs/run.py, jobs/compact.py, mapping.yaml, tests de conectores. (REVE, Reino Unido, Corea, nuevas fuentes.)
- WEB Y UX: site/ (app.js, i18n.js, style.css, HTML), jobs/build_site.py, tests/e2e. Cualquier texto nuevo va en los 3 idiomas.
- OPERACIÓN Y CI: .github/workflows/, jobs/alerts.py, tools/, configuración de GitHub (con gh), vigilancia de capturas y 429.
- INVESTIGACIÓN: análisis sobre los datos (DuckDB/notebooks en samples/ o un directorio nuevo), metodología (site/metodologia.html), borrador del artículo.
Ficheros COMPARTIDOS (conflictos probables; haced commits pequeños y `git pull --rebase` antes de cada push): docs/CHANGELOG.md, GUIDE.md, site/i18n.js, site/app.js.
Cada agente anuncia en su commit/entrada de CHANGELOG qué ha tocado. Si dos carriles necesitan el mismo fichero, el segundo espera al CI verde del primero.

# DEFINICIÓN DE "HECHO"
Tests pasando en local y CI en verde; documentación actualizada; si afecta a producción, comprobado con `gh run list/view` tras el siguiente ciclo; y un informe
honesto de lo verificado y lo pendiente. Lo que dependa del propietario (claves, correos, licencias, decisiones) se lista aparte, no se improvisa.

# LO QUE SIGUE (prioridad; el detalle y los dueños están en docs/HANDOFF.md §12)
Vigilar REVE (429) · aislar fallos por feed en el Reino Unido · perfil por estación y ficha por país · estimaciones marcadas como tales · análisis del estudio.
Pendiente del propietario: clave de Corea, correos a operadores del Reino Unido, disparador externo, licencias NL/FI, DOI, decisiones sobre CSV/licencia/privado.
```
