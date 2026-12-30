# Traspaso del proyecto (hand-off) — estado a 2026-12-09

Documento pensado para que una persona o una IA (por ejemplo, un equipo de agentes en Antigravity) entienda **qué es el proyecto, cómo está
construido, qué decisiones se tomaron y por qué, cómo se opera y qué falta**. Complementa a `AGENTS.md` (reglas), `GUIDE.md` (guía viva)
y `DATA_DICTIONARY.md` (esquema). Si algo de aquí contradice al código, manda el código: corrige este documento.

## 1. Qué es y para qué
- **Datalogger autónomo de puntos de recarga de coches eléctricos en Europa**, con web pública y una base de datos histórica.
- **Fin último: un estudio académico publicable** (disponibilidad y ocupación por hora/día, fiabilidad por operador, cobertura, cruce con precio
  de la electricidad y clima). Los autores son **Pol Mestrich Palau y Maria Teresa Sellart Garcia**. La publicación será **con los datos obtenidos**, no con el software.
- Segundo fin: base para productos futuros (mapas, recomendador de dónde/cuándo cargar, predicción de ocupación).
- **Restricciones del propietario:** funcionar sin tener el PC encendido, **gratis y sin tarjeta**; no compartir por ahora ni datos ni software
  (repositorio público pero **sin licencia: todos los derechos reservados**; datos en bruto privados); proyectos fuera de Europa serán una fase futura.
- Idioma de trabajo y de la web: **español** (la web también en inglés y francés).

## 2. Mapa del repositorio
```
connectors/<fuente>/     un conector por fuente, aislados (si cae uno, el resto sigue). base.py = interfaz; ocpi_common.py = utilidades OCPI
                         cada uno con mapping.yaml (código original de estado -> estado normalizado)
core/                    http.py (reintentos, límites), storage.py (local / Hugging Face / S3), cdc.py (captura de cambios),
                         schemas.py (esquemas Parquet y estados), clean.py (limpieza, cajas geográficas), runlog.py (ingestion_runs)
jobs/                    run.py (capturas), compact.py, profiles.py, context.py, build_site.py (genera la web), alerts.py (issue de alerta),
                         check.py, check_stale.py, backup.py
site/                    la web estática: index.html, metodologia.html, app.js, i18n.js (es/en/fr, se edita a mano), style.css, fonts/
tools/                   utilidades de operación: health.py (salud de la captura), dev_site.py (web local con datos reales), live_axe.py
probes/                  sondas para descubrir/verificar fuentes (kr_probe.py, uk_probe.py, ...); la salida va a probes/out/ (ignorada)
tests/                   unitarios (pytest) y tests/e2e (navegador real, Playwright)
docs/                    CHANGELOG, COUNTRIES, UK_OPERATORS, KOREA_SETUP, EXTERNAL_TRIGGER, EMAILS, AUDIT_2026-12-04, AUDIT_2026-12-29 (ver «Estado de los hallazgos»), este HANDOFF
.github/workflows/       la "producción": ver §4
```

## 3. Flujo de datos
```
fuentes abiertas ──► connectors ──► jobs/run.py ──► core/cdc.py ──► Hugging Face (dataset PRIVADO, Parquet ZSTD)
 (OCPI, OICP, DATEX II,                 │                              dynamic/ static/ tariffs/ meta/ state/
  CSV, API REVE...)                     └─ ingestion_runs (una fila por intento: ok, http, latencia, error)
                                                                          │
                                  jobs/build_site.py ◄────────────────────┘  (lee agregados)
                                         │
                                         ▼
                       GitHub Pages: https://polimaite.github.io/EVChargers/   (datos AGREGADOS)
```
- **Dinámico = CDC (solo cambios) + keyframe diario.** Un hueco solo significa «sin cambios» si `ingestion_runs` muestra una captura correcta en esa ventana.
  Un EVSE que desaparece genera un *tombstone* (`status=0`, `status_raw="__MISSING__"`) y, en fuentes paginadas, solo tras faltar en **dos** barridos seguidos (`confirm_missing`).
- Estados normalizados: UNKNOWN 0, AVAILABLE 1, OCCUPIED 2, OUT_OF_ORDER 3, RESERVED 4, CHARGING 5, OPERATIONAL 6 (**solo REVE; nunca se suma a «libres»**).
  Siempre se guarda `status_raw`. Un código no mapeado es UNKNOWN. **No se inventan datos.**

## 4. Workflows (GitHub Actions) — la producción
| Workflow | Cuándo | Qué hace |
|---|---|---|
| `dynamic.yml` | cron `2,32 * * * *` | **4 ciclos de captura por ejecución** (14 min entre ellos); NL, IE, FI, LT, CH. Una en curso + una en cola = captura casi continua |
| `reve.yml` | `10 * * * *` y `20 4 * * *` | 2 barridos de estado por ejecución (~30 min entre ellos); catálogo de España a las 04:20 |
| `dynamic-slow.yml` / `static-slow.yml` | cada 3 h / domingos | Alemania (MobiData BW): barrido completo de madrugada (~26-85 min) y solo cambios el resto del día |
| `daily.yml` | 03:30 UTC | estático, tarifas, compactación, perfiles horarios, contexto |
| `site.yml` | `7,37 * * * *` y push en `site/**` | construye y publica la web; ejecuta `jobs.alerts` y `jobs.check_stale` |
| `ci.yml` | push / PR | trabajo `test` (unitarios) y `e2e` (navegador). Si e2e falla, deja el resumen como anotación visible |
| `keepalive.yml` | quincenal | commit vacío contra la desactivación del cron por inactividad |
| `uk.yml` | `25 * * * *` y `50 4 * * *` | Reino Unido (Eco-Movement / IONITY UK + GRIDSERVE + Shell Recharge desde 2026-12-16): 2 capturas dinámicas/h + catálogo y tarifas diarios; `ubitricity` preparado (`enabled: false`) y `char.gy` desactivado (403 a IP de GitHub) |
| `at.yml` / `pl.yml` / `pt.yml` / `dk.yml` | `7`, `12`, `12` y `22 * * * *`, más uno diario | Austria, Polonia, Portugal y Dinamarca: 2 capturas por ejecución (~25 min entre ellas) y catálogo diario |
| `kr.yml` | **solo manual** | Corea del Sur preparada, sin clave todavía |
- **El cron de GitHub es poco fiable** (llega ~1 vez por hora a los workflows con cron frecuente y salta ejecuciones). Por eso las capturas se hacen **varias veces dentro de un mismo job**.
  Grupos de concurrencia separados por fuente (`datalogger`, `-reve`, `-slow`, `-daily`, `-uk`, `-kr`, `pages`): GitHub conserva UNA ejecución pendiente por grupo.
- Todas las acciones están **fijadas por SHA** (Actions lo exige) y los permisos por defecto son de solo lectura.

## 5. Fuentes
| Fuente (id) | Capas | Cadencia real | Notas y límites |
|---|---|---|---|
| Países Bajos `nl_ndw` | dinámico, estático, tarifas | ~15 min (78-80/96 al día) | distingue CHARGING; licencia **por confirmar** con NDW |
| Irlanda `ie_tii` | idem | ~15 min | CC BY 4.0 |
| Finlandia `fi_digitraffic` | idem | ~15 min | licencia **por confirmar** |
| Lituania `lt_vialietuva` | dinámico, estático | ~15 min | estados por «ranura»: no casan con conectores en ~45 % de estaciones |
| Suiza `ch_ichtanke` | dinámico, estático, tarifas (CHF, sin IVA) | ~15 min | OCPI 2.3 (BFE, desde 2026-12-19): `/locations` + `/status` por cursor; distingue CHARGING (el feed OICP antiguo, solo «Occupied», se retiró el 2026-12-18) |
| Alemania `de_bnetza` (registro BNetzA) | solo estático | semanal (`static-slow.yml`) | CSV ~60 MB en streaming; una fila por punto de carga; no se muestra en la web (evita duplicar `de_mobidata`), se guarda para el estudio |
| Alemania `de_mobidata` (parcial) | dinámico, estático | cada 3 h | solo fuentes con tiempo real (~53.700 ubicaciones, ~150.000 puntos); 429 si se va deprisa (pausa 8 s) y más entre las 9 y las 17 h UTC. Barrido completo una vez al día (0–6 h UTC); el resto, solo cambios (`/evses?modified_since`). Sin completo en 48 h, la captura falla a propósito |
| **España `es_reve`** (Red Eléctrica) | dinámico (booleano operativo), estático | 2 barridos/h (~28/32 al día) | clave personal, **sin uso comercial**, 5 consultas/h por consulta + límite global **no declarado**; ~450 páginas por barrido (~12 min); dos 429 en 24 h; sin reintentos ante 429 (enfriamiento hasta la hora siguiente); umbral de completitud 99,5 %; claves `_2`/`_3` solo como respaldo ante 401 |
| España `es_nap` (DGT) | estático | diario | el catálogo de REVE lo sustituye en el mapa |
| Francia `fr_irve` | estático + dinámico | 15 min (catálogo diario) | estado solo en ~2/3 de los puntos; >7 días = `UNKNOWN`; sin «cargando» |
| Luxemburgo `lu_chargy` | estático + dinámico | 15 min (catálogo diario) | solo la red Chargy; `OFFLINE` = `UNKNOWN`; CC0 |
| Austria `at_econtrol` | estático + dinámico | 30 min (catálogo diario), `at.yml` | ~43.000 puntos; atribución «Datenquelle: E-Control»; precios no guardados aún |
| Polonia `pl_eipa` | estático + dinámico | 30 min (catálogo diario), `pl.yml` | ~15.000 puntos; límite de descargas por hora; sin licencia declarada: no se publica |
| Portugal `pt_mobie` | estático + dinámico | 30 min (catálogo diario), `pt.yml` | ~20.000 puntos MOBI.E; licencia sin confirmar: no se publica |
| Dinamarca `dk_spirii` | estático + dinámico | 30 min (catálogo diario), `dk.yml` | solo Spirii, 22 peticiones por barrido; licencia sin confirmar: no se publica |
| Ubitricity `uk_ubitricity` | estático + dinámico + tarifas | `ubitricity.yml` (programación en pausa) | cambios con `date_from`; barrido completo diario; sin capturas: su feed está vacío desde el 22/12/2026 y sus puntos llegan ahora por la cuenta de Shell (ver `docs/UK_OPERATORS.md`) |
| Noruega `no_nobil` / Suecia `se_nobil` | estático | diario (`daily.yml`) | NOBIL API v3 (CC BY 4.0): ~34,3k EVSE (NO) y ~66,9k (SE), solo conectores eléctricos; tiempo real requiere suscripción WebSocket aparte en `data.enova.no` |
| Reino Unido `uk_ocpi` | dinámico, estático, tarifas | 2 barridos/h (`uk.yml`) | Eco-Movement (IONITY UK, 94 ubicaciones / ~968 EVSE, `token_raw`, OGL v3.0) + GRIDSERVE (activado 2026-12-14: 207 ubicaciones publicadas, ~2.422 EVSE, 7 tarifas GBP, auth `header` `ec-subscription-key`, `paginate: false`, `OUT_OF_ORDER`) + Shell Recharge (activado 2026-12-16: 269 ubicaciones, 1.404 EVSE hasta 400 kW, 309 tarifas GBP, `auth: bearer`); total 4.794 EVSE y 319 tarifas GBP. `ubitricity` preparado (`enabled: false`, 12.630 ubicaciones, pendiente estrategia delta/lenta) y `char.gy` desactivado por 403; ver `docs/UK_OPERATORS.md` |
| Corea del Sur `kr_ev` | dinámico, estático | **sin activar** | K-eco/data.go.kr, clave gratuita pendiente; ver `docs/KOREA_SETUP.md` |
Detalle y verificaciones en `docs/COUNTRIES.md`. **No existe histórico público de estado en ningún país**: hay que acumularlo (por eso importa no perder capturas).

## 6. La web (`site/`)
- **5 pestañas** (Resumen, Mapa, Evolución, Calidad, Datos) con patrón ARIA de pestañas, teclado y enlaces directos (`#mapa`…).
- **Idiomas es/en/fr:** el español vive en el propio HTML (`data-i18n="clave"`); `site/i18n.js` contiene las traducciones (`T.en`, `T.fr`) y los textos generados por JS (`tt("clave")`).
  **Se edita a mano; no hay paso de compilación.** Un test falla si falta una clave. La tabla de fuentes y licencias sale de `SRC_ROWS` (orden alfabético por idioma).
- **Estado en la URL** (`syncUrl()` / `applyUrlState()`): idioma, país, color, estados, gráfica, patrón semanal, vista del mapa; botón «Enlace». Los valores se validan.
- **Mapa** MapLibre (OSM) con grupos numerados, panel flotante de filtros, buscador de ciudades y «Mi ubicación» (todo local). **Sin WebGL el mapa se degrada y el resto sigue funcionando.**
- **Resumen:** tarjetas con quesito interactivo (porcentaje en el centro, valor de la porción al pasar el ratón o tocar) y cifras absolutas; tabla comparativa ordenable en «Datos».
- **Accesibilidad:** axe-core WCAG 2.1 AA a 0 violaciones; el estado nunca depende solo del color (formas y trazos); CSP por `<meta>` sin scripts en línea; fuentes autoalojadas.
- `jobs/build_site.py` genera `site_out/` (JSON agregados + copias con hash en el nombre). **Corea y Reino Unido se ocultan hasta tener su primera captura correcta.**
- **No se muestran datos en bruto.** Hay dos botones CSV de agregados (resumen y series de 24 h): el propietario debe decidir si se mantienen.

## 7. Calidad y verificación
- Unitarios: `LOCAL_ONLY=1 .venv/Scripts/python -m pytest -q tests` (116 + 1 omitido). `tests/conftest.py` limpia credenciales y **bloquea la red real**.
- Navegador real: `pip install playwright pytest` y `E2E_CHANNEL=chrome python -m pytest tests/e2e` (usa el Chrome instalado). Datos de ejemplo en `tests/e2e/fixtures/web_data/`.
- Accesibilidad de la web publicada: `python tools/live_axe.py`. Salud de la captura: `python -m tools.health`. Web local con datos reales: `python -m tools.dev_site`.
- Alertas: `jobs/alerts.py` mantiene **un** issue `alerta-datos` (umbral max(4 h, 4 ciclos)); `check_stale` falla el job a las 3 h.
- **Regla:** toda funcionalidad nueva lleva tests; si toca la web, también una prueba de navegador. Tras cada `push`, esperar a que `ci` quede en verde.

## 8. Operación diaria
- `gh` (GitHub CLI) está instalado en `~/bin` (en el PATH del usuario). Cuentas: **`POLiMAITE` (activa; aquí vive el proyecto)** y la cuenta personal del propietario (**no tocar sin que el propietario lo pida**; si se cambia, volver a POLiMAITE).
- Útil: `gh run list --workflow reve`, `gh run view <id> --log` (log completo), `gh workflow run <nombre>`, `gh secret set <NOMBRE>`, `gh issue list --label alerta-datos`.
- Secretos de GitHub: `HF_REPO`, `HF_TOKEN`, `REVE_API_KEY`, `REVE_API_KEY_2`, `REVE_API_KEY_3`, `UK_ECOMOVEMENT_TOKEN`, `UK_GRIDSERVE_TOKEN`, `UK_SHELL_TOKEN`, `UK_UBITRICITY_TOKEN`, `NOBIL_API_KEY` (+ `AT_ECONTROL_API_KEY`, `PL_EIPA_TOKEN`). Previstos: `KR_API_KEY`, `UK_*_TOKEN`. En local, todo en `.env` (ignorado por git).
- **Con credenciales reales en `.env`, `jobs.run` escribe en el dataset REAL.** Para probar en local: `LOCAL_ONLY=1` y `DATA_DIR=./data`.

## 9. Entorno del propietario y trampas
- **Windows 11, sin permisos de administrador** (instalar solo en carpetas de usuario; las herramientas portables viven en `~/bin (carpeta de usuario)`: `gh`, `duckdb`, `jq`, `ruff`, `uv`).
- **Shell Git Bash:** la herramienta de ejecución **colapsa las barras invertidas dobles** y los *heredocs* con comillas anidadas se rompen. Para ficheros, usar la herramienta de escritura de ficheros; en scripts evitar `\\n`, `\\s`… (usar `chr(10)`, `[.]`, `paste -sd`).
- Usar `python -X utf8` al imprimir acentos. `python -I` ignora variables de entorno. `load_dotenv()` no funciona desde stdin.
- **`.gitignore` ignora cualquier carpeta llamada `data/`** (los datos de ejemplo de los tests se llaman `web_data/` por eso).
- La CSP de la web impide `add_script_tag` y `wait_for_function` en Playwright: usar `bypass_csp=True` (axe) o esperas por selector.
- Un panel oculto no mide su tamaño (gráficas y mapa se redibujan al mostrarse). `syncUrl()` reescribe la URL desde el arranque: lo que se lea de la URL debe leerse una sola vez.
- Los WAF de algunos operadores bloquean tras pocas peticiones seguidas o a IP de GitHub (char.gy): **pausa entre peticiones y nunca sondeos en bucle**.
- En Windows, `LocalStorage.put` reintenta el renombrado por antivirus (`PermissionError`). Listar `meta/ingestion_runs/` entero en HF es lento: filtrar por día y descargar en paralelo (`_read_many`).

## 10. Decisiones clave y por qué
| Decisión | Motivo |
|---|---|
| Parquet + DuckDB, CDC + keyframe | portátil, ~4× menos espacio; `ingestion_runs` resuelve «sin cambios» frente a «sin captura» |
| Hugging Face (dataset privado) + GitHub Actions | gratis y sin tarjeta; descartados Drive (OAuth frágil) y R2 (tarjeta) |
| Repositorio **público** | minutos de Actions ilimitados y Pages gratis. **Pasarlo a privado pararía la captura (2.000 min/mes frente a ~1.000 al día) y la web.** Si algún día se quiere: migrar antes la captura a un *runner* propio siempre encendido (Oracle Always Free, Raspberry o mini PC) y la web a otro host |
| Sin licencia por ahora | los autores no quieren compartir; se decidirá con los resultados (candidata para el código: PolyForm Noncommercial; para datos agregados: CC BY-NC 4.0) |
| Varias capturas por job | el cron de GitHub se salta ejecuciones |
| `confirm_missing`, 99,5 % de completitud en REVE | el feed cambia mientras se pagina; evita falsas desapariciones sin tirar barridos sanos |
| «Operativo» ≠ «libre» (REVE) | solo informa operativo/fuera de servicio |
| Estado compartible en la URL | poder citar una vista concreta en el artículo |

## 11. Estado actual
Todo lo anterior funciona en producción. Última medición (24 h): NL/IE/FI/LT/CH 78-80 de 96 capturas (~82 %), Alemania 8/8, REVE 28/32, CI en verde,
web con 0 violaciones de accesibilidad. Detalle cronológico en `docs/CHANGELOG.md`.

## 12. Pendientes (con dueño)
**Del propietario (el agente no puede ni debe hacerlo solo):**
1. Clave gratuita de **data.go.kr** (Corea) → luego sonda y activación (`docs/KOREA_SETUP.md`).
2. Correos al resto de operadores del Reino Unido (Eco-Movement/IONITY UK, GRIDSERVE y Shell Recharge ya activos; Ubitricity preparado con clave pendiente de decidir delta `date_from` o cadencia lenta; plantilla en `docs/UK_OPERATORS.md`) o a char.gy para que permita las IP de GitHub; suscripción en `https://data.enova.no/signup` («NOBIL Real-time») si se quiere estado en vivo de Noruega y Suecia.
3. **Disparador externo** (cron-job.org) para no depender del cron de GitHub (`docs/EXTERNAL_TRIGGER.md`).
4. Cerrar licencias de **Países Bajos y Finlandia**; pedir a Red Eléctrica ampliación de cuota e histórico (`docs/EMAILS.md`).
5. **DOI en Zenodo** de una versión citable de los datos agregados (cuando se decida publicar).
6. Decidir: los **botones CSV** de la web; la **licencia** definitiva; **migrar a privado** (ver §10) o no; los **5 PR de Dependabot** abiertos (subidas mayores de acciones; no fusionar sin pedirlo).
7. Pedir nuevas claves de REVE si hacen falta; revocar las claves de Cloudflare pegadas en chats antiguos (ya no se usan).

**Del equipo técnico (orden de prioridad sugerido):**
0. Un operador de `uk_ocpi` caído más de 4 h abre la alerta de datos (issue) y figura en la tarjeta de la web desde las 3 h; `python -m tools.health` da el detalle.
1. Vigilar REVE: si los 429 pasan de ~3/día, bajar a 1 barrido/h; probar barrido con páginas en paralelo solo con visto bueno.
2. ~~Aislar fallos por feed en `uk_ocpi`~~ (hecho 2026-12-19; vigilar `ingestion_runs.error` por feeds caídos).
3. Perfil por estación (cómo suele estar cada punto a cada hora) acotado por tamaño; ficha por país.
4. Estimaciones (kW/consumo): siempre marcadas como **estimación, no medida**; documentar el error.
5. Más fuentes con estado en vivo (ver `docs/COUNTRIES.md`); pruebas con lector de pantalla (NVDA/VoiceOver).
6. Análisis del estudio: notebooks DuckDB sobre el histórico (`samples/README.md` tiene las consultas base).

## 13. Reglas para quien trabaje aquí
1. Lee `AGENTS.md`, esta guía y `GUIDE.md` antes de tocar nada. Documenta cada cambio (`docs/CHANGELOG.md`, `GUIDE.md`, `DATA_DICTIONARY.md` si cambia el esquema).
2. **Nunca** secretos en el repositorio, en logs ni en mensajes; si uno aparece en un chat, hay que rotarlo. No imprimas claves completas.
3. No compartas datos ni código fuera de lo ya público; no cambies la visibilidad ni la licencia del repositorio; no fusiones PR de terceros sin permiso explícito.
4. Rigor científico y respeto de límites y licencias de cada fuente. No sondees APIs con cuota estricta sin necesidad.
5. Cambios de producción pequeños, con tests, un `push` a `main` cada vez y **esperar al CI en verde**. Sin force-push (la rama lo impide). Si algo falla, arréglalo antes de seguir.
6. Informa con honestidad: qué se verificó y qué no, y qué depende del propietario. Escribe en español con todos los acentos.
