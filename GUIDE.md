# Guía del proyecto (documento vivo)

> Última actualización: 2026-12-04 (tras la auditoría integral: ver `docs/AUDIT_2026-12-04.md`). Si cambias algo, actualiza este documento y `docs/CHANGELOG.md`.

## 1. Objetivo
Recolectar, normalizar y guardar **datos históricos de puntos de recarga de vehículos eléctricos** (España y Europa) para:
1. **Estudio académico publicable**: disponibilidad y ocupación (horas, días, estacionalidad), precios y horas baratas,
   cobertura territorial, fiabilidad por operador, cruce con precio de la electricidad y clima.
2. **Base para productos futuros**: mapas, recomendador de dónde/cuándo cargar, predicción de ocupación.

El propietario (usuario de GitHub `POLiMAITE`) quiere que funcione **sin tener el PC encendido**, gratis y sin tarjeta.

## 2. Arquitectura (resumen)
```
Fuentes abiertas (NL, IE, CH, ES, FR)        GitHub Actions (cron)             Hugging Face (dataset privado)
  OCPI / OICP / DATEX II / CSV   ─────►  jobs/run.py  (dynamic / static /  ─────►  Parquet ZSTD
                                          tariffs / compact)                      dynamic/ static/ tariffs/ meta/
                                          jobs/build_site.py  ─────►  GitHub Pages (web con mapa y gráficas)
```
- `connectors/<fuente>/`: un conector por fuente, interfaz común en `connectors/base.py`. Los de OCPI comparten
  `connectors/ocpi_common.py`. Cada uno tiene un `mapping.yaml` con el diccionario código-original → estado normalizado.
- `core/`: `http.py` (reintentos, backoff, limitador por hora), `storage.py` (local / Hugging Face / S3), `cdc.py`
  (captura de cambios), `schemas.py` (esquemas Parquet y estados), `runlog.py` (`ingestion_runs`).
- `jobs/`: `run.py` (capturas), `compact.py` (compactación diaria), `check.py` (comprobar almacén), `build_site.py` (web).
- `site/index.html`: web estática (MapLibre + SVG). `site_out/` es la salida generada (no se versiona).
- `.github/workflows/`: `dynamic.yml` (cron `2,32 * * * *`, 2 capturas de 15 min por ejecución), `reve.yml` (España/REVE), `ci.yml` (tests), `dynamic-slow.yml` (cada 3 h: Alemania), `static-slow.yml` (semanal: catálogo de Alemania),
  `daily.yml` (03:30 UTC: estático, tarifas, compactación, perfiles horarios, contexto), `site.yml` (cada 30 min: genera y publica la web),
  `keepalive.yml` (commit vacío quincenal contra la desactivación del cron). **El cron de GitHub es poco fiable** (medido: ~1 de cada 5 ejecuciones en las primeras horas): ver `docs/EXTERNAL_TRIGGER.md`.
- `probes/`: scripts de inspección usados al descubrir fuentes (histórico del proceso; la salida va a `probes/out/`, ignorada).

## 3. Modelo de datos (ver `DATA_DICTIONARY.md` para el detalle)
- **Estados normalizados:** UNKNOWN 0, AVAILABLE 1, OCCUPIED 2, OUT_OF_ORDER 3, RESERVED 4, **CHARGING 5**. Siempre se guarda
  también `status_raw`.
- **Dinámico = CDC (cambios) + keyframe diario.** Primer ciclo de cada día UTC: `keyframe.parquet` (estado completo). Resto:
  `events_HHMMSS.parquet` solo con EVSE que cambiaron; la compactación nocturna los une en `events.parquet`.
  Un hueco solo significa «sin cambios» si `ingestion_runs` muestra una ejecución correcta en esa ventana.
- **Estático y tarifas:** se escriben solo cuando cambia el contenido (hash). `first_seen/last_seen` se derivan comparando capturas.
- **Calidad:** `meta/ingestion_runs/…` con latencia, HTTP, registros, % nulos/UNKNOWN, errores.

## 4. Fuentes y estado (detalle en `docs/COUNTRIES.md`)
| Fuente | Integrada | Capas | CHARGING |
|---|---|---|---|
| Países Bajos (NDW/DOT-NL, OCPI) | sí | dinámico + estático + tarifas | sí |
| Irlanda (TII/ZEVI, OCPI 2.2.1) | sí | dinámico + estático + tarifas | sí |
| Suiza (BFE ich-tanke-strom.ch, OICP) | sí | dinámico + estático | **no** (solo Occupied) |
| España (NAP DGT, DATEX II) | sí | solo estático (sin estado ni precios) | — |
| Francia (IRVE data.gouv.fr) | sí | solo estático | — |
| Finlandia (Fintraffic Digitraffic) | sí | dinámico + estático + tarifas (precios sin IVA: ver `tax_included`) | sí |
| Lituania (Via Lietuva, DATEX II) | sí | dinámico + estático; **limitación**: estados por «ranura», no casan con los conectores de la tabla en ~45 % de las estaciones | sí |
| Alemania vía MobiData BW (OCPDB, OCPI 2.2) | sí, **parcial** | dinámico cada 3 h + estático semanal. Solo las 14 fuentes con tiempo real (~50 000 ubicaciones; el resto de las 112 000 son del registro BNetzA sin estado). Filtro `source_uid`, `limit=400`, pausas de 8 s y reintentos ante 429 (límite de uso muy estricto: ~125 peticiones, ~40 min por captura). Fuera `opendata_swiss` (duplica Suiza). Licencias CC0 / CC BY 4.0 (algunas sin declarar). Precios sin comprobar | sí |
| REVE (España) | **pendiente de acceso** (solicitado por el propietario) | probable estado+precio OCPI | por ver |
Sin registro/clave: Austria (E-Control), Alemania dinámico (Mobilithek), Noruega/Suecia (NOBIL), Polonia, Eslovenia, etc.
**No existe histórico público de estado en ningún país**: hay que acumularlo desde ahora o pedirlo (ver `docs/EMAILS.md`).

REVE: API interna de su web `https://www.mapareve.es/api/public/v1` (rutas vistas en el JS: `/stats` funciona;
`/locations`, `/markers`, `/cpos`, `/facilities`, `/connector_types`…). `GET /locations` dio 404 (probablemente POST con filtro).
**Límite 5 peticiones/hora**; no sondear sin necesidad. Esperar al acceso oficial.

## 5. Decisiones y por qué
| Decisión | Motivo |
|---|---|
| Parquet + DuckDB | portátil, rápido, análisis en cualquier entorno |
| CDC + keyframe en vez de snapshots | ~4× menos espacio; `ingestion_runs` cubre la ambigüedad «sin cambios / sin captura» |
| **Hugging Face (dataset privado, 100 GB gratis)** | sin tarjeta, hecho para datasets. Descartados: **Google Drive** (sin API S3, tokens OAuth que caducan a 7 días en modo pruebas, cuota de service accounts), **Cloudflare R2** (exige tarjeta) |
| No guardar fichero de «último estado» | en HF cada versión cuenta para la cuota; el estado se reconstruye de keyframe + eventos del día |
| Escrituras agrupadas en 1 commit por ejecución | límites de API de HF (recomienda 50-100 ficheros/commit) |
| GitHub Actions para el cron | gratis en repo público; **puede retrasar/saltar ejecuciones** (queda en `ingestion_runs`) y desactiva crons tras 60 días sin actividad |
| Fallar en rojo en CI si no hay almacén remoto | un bug real: sin secretos caía a disco efímero y terminaba «en verde» sin guardar nada |
| Estado `CHARGING` añadido a los cinco pedidos | las fuentes OCPI lo distinguen y es clave para contar coches cargando |

## 6. Estado actual (actualizar)
- ✅ Conectores NL, IE, CH, FI, LT, ES, FR; 18 tests pasan (`LOCAL_ONLY=1 python -m pytest -q tests`).
- ✅ Auditoría integral hecha y corregida (`docs/AUDIT_2026-12-04.md`): tombstones, feed parcial, limpieza, workflows endurecidos.
- ✅ Nube funcionando: `dynamic-15min` y `daily-static-and-compact` en verde escribiendo en Hugging Face.
- ✅ Web generada y probada en local con datos reales (`jobs/build_site.py`, `site/index.html`, workflow `site.yml`).
- ⏳ **Falta activar GitHub Pages** (Settings → Pages → Source: *GitHub Actions*) y lanzar `publish-site`.
- ⏳ **Disparador externo** de la captura de 15 min (`docs/EXTERNAL_TRIGGER.md`): requiere token y cuenta en cron-job.org (lo hace el propietario).
- ✅ Web v2: cifras globales, tema oscuro, color por potencia, patrón semanal, calidad de los datos. Contexto (precio mayorista y clima) en `jobs/context.py`.
- ✅ REVE: acceso APROBADO (2026-12-04; clave en `.env` como `REVE_API_KEY`, cabecera `x-api-key`, válida hasta 2027-12-04). **API correcta: `https://www.mapareve.es/api/external/v1`** (spec en `/docs/api-docs.json`; NO `/api/public/v1`). **Límite oficial: cada consulta máx. 5 veces/hora + límite global (desconocido); al agotarlo hay que esperar a la hora siguiente.** Máx. 100 elementos/página. Verificado 2026-12-05: 44.771 EVSE y 13.964 locations. `/evses/operational_status` (masivo, filtro `date_from` para cambios) solo da estado OPERACIONAL booleano, SIN `CHARGING`; el estado completo (AVAILABLE/CHARGING/...) solo está en `/evses/{id}/status`, uno a uno (inviable: 44k EVSE a 5/h). `/locations` es estático (sin estado). Plan viable: snapshot diario de operational_status (~448 págs) + delta horario con `date_from`; tarifas en `/connectors/tariffs`. **Conector `es_reve` HECHO (2026-12-05)**: dinámico cada 30 min (~448 págs (REVE no declara límite global; 2 barridos/h = 2/5 del límite por consulta), pausa 0,7 s (antes 1,5 s; ver CHANGELOG 2026-12-06), sin reintentos ante 429) y catálogo diario (~140 págs) vía `.github/workflows/reve.yml`; estado nuevo `OPERATIONAL`(6). **Requiere el secreto de GitHub `REVE_API_KEY`** (lo añade el propietario). Límite global desconocido: vigilar 429 en `ingestion_runs`. Pedida ampliación a Red Eléctrica. Pendiente: tarifas, delta con `date_from`, guardar `last_operational_status_updated`. Condiciones: clave personal e intransferible, SIN uso comercial, mención explícita de Red Eléctrica de España como fuente (correo cortado, falta el final). **Claves de reserva (`REVE_API_KEY_2/_3`): el conector solo cambia si la clave actual da 401/403 (inválida/caducada/revocada); ante 429 NO cambia. No usarlas jamás para multiplicar el límite.**
- ⏳ Emails de petición de histórico preparados (`docs/EMAILS.md`), **no enviados**.
- ⚠️ Claves de Cloudflare (`cfat_…`, `cfk_…`, access key de R2) y un token pegados en chat: **deben revocarse** (ya no se usan).
- ✅ Alemania verificada en local (2026-12-04, `LOCAL_ONLY=1`): 135.104 registros, sin 429, ~10,6 min. Falta que `dynamic-slow` se ejecute en la nube (nunca ha corrido; `publish-site` falla en `check_stale` por `de_mobidata` hasta entonces): lanzarlo a mano en Actions y montar `docs/EXTERNAL_TRIGGER.md`.

## 7. Pendientes / backlog (prioridad aproximada)
1. Activar Pages y verificar la web pública.
2. Pendientes de la auditoría (O(n²) de descargas por ciclo, keepalive del cron, tests con fixtures): ver `docs/AUDIT_2026-12-04.md`.
3. ~~Conector Alemania~~ hecho (parcial). Pendiente: precios/tarifas de Alemania y ampliar fuentes.
4. REVE cuando haya acceso (respetar 5 req/h; ver §4).
5. Contexto: ESIOS (precio PVPC/spot, necesita token), ENTSO-E, Open-Meteo (clima), festivos.
6. Estimación de kW/consumo y combustible ahorrado: **estimación, no medida** (CHARGING × potencia × factor de utilización
   calibrado con datos de sesiones, p. ej. ElaadNL). Documentar el error.
7. Al tener permisos de administrador: instalar `gh` para automatizar secretos, workflows y `git push`.
8. Dinamarca (Spirii, abierto), Austria y Alemania (requieren registro gratuito), confirmar licencias (NL, FI).
9. Carpeta `samples/` con muestras pequeñas y notebook/consultas DuckDB de ejemplo.
11. ✅ Hecho 2026-12-04: página `site/metodologia.html` (metodología, limitaciones, fuentes/licencias, cómo citar; enlazada en el pie) y `python -m jobs.backup` (copia incremental local del dataset de HF; **sin probar contra el dataset real**; ejecutar mensual y guardar fuera del PC/HF). Pendiente: automatizar la copia y publicar instantánea citable (Zenodo) cuando las licencias lo permitan.
10. **Proyecto futuro (fuera de Europa):** sondear Corea del Sur (data.go.kr, estado casi en vivo, clave gratuita; la mejor candidata), EE. UU./Canadá (NREL/AFDC: cobertura, casi sin estado) y Open Charge Map (solo cobertura). Sin verificar aún: comprobar licencia, límites y si distinguen CHARGING. Australia/NZ/Japón/China/India: sin feed abierto útil.

## 8. Cómo añadir un conector (receta)
1. Sondea la fuente en `probes/` (¿abierta? ¿estático/dinámico/tarifas? ¿distingue CHARGING? ¿licencia? ¿límites?).
2. Crea `connectors/<id>/connector.py` (+ `__init__.py`, `mapping.yaml`) heredando de `Connector` (o `OcpiConnector`).
   Implementa `fetch_dynamic` / `fetch_static` / `fetch_tariffs` devolviendo `Fetched`. Mapea estados en `mapping.yaml`.
3. Regístralo en `REGISTRY` (`jobs/run.py`) y en `SOURCES` (`jobs/build_site.py`).
4. Pruébalo en local: `python -m jobs.run dynamic --sources <id>` con `DATA_DIR=./data`.
5. Añade tests, actualiza `docs/COUNTRIES.md`, `GUIDE.md`, `DATA_DICTIONARY.md` y `docs/CHANGELOG.md`.

## 9. Operación y diagnóstico
- Local: `.env` con `HF_REPO` y `HF_TOKEN` (no se versiona). `python -m jobs.check` valida el almacén.
- **Pruebas locales: exporta `LOCAL_ONLY=1`** (y opcionalmente `DATA_DIR`). Sin ello, si `.env` tiene credenciales de HF, `jobs.run` **escribe en el dataset real**.
- Contexto: `python -m jobs.context` (precio day-ahead Energy-Charts, clima Open-Meteo). Perfiles: `python -m jobs.profiles --days N`.
- Alerta: `site.yml` ejecuta `jobs.check_stale` y falla (email de GitHub) si una fuente en vivo lleva >3 h sin captura correcta; `jobs.run` sale con código 1 si alguna fuente falla.
- Nube: secretos de GitHub `HF_REPO` (ej. `usuario/dataset`) y `HF_TOKEN`: **dos secretos separados**, solo el valor.
- Si un workflow sale rojo con «Almacenamiento remoto no configurado», faltan o están vacíos los secretos.
- Ver datos: `duckdb.sql("select * from read_parquet('data/dynamic/**/*.parquet', hive_partitioning=true)")` tras descargar
  el dataset, o usar `huggingface_hub`.
- Trampas conocidas: Windows necesita `tzdata` (ya en `requirements.txt`); `python -I` ignora `PYTHONIOENCODING` (usar `-X utf8`);
  `load_dotenv()` no funciona desde stdin (usar `dotenv_values(ruta)`); el nombre de bucket S3 mínimo 3 caracteres.

## 7bis. Glosario
EVSE = punto de recarga individual; estación/ubicación = conjunto de EVSE en un sitio; OCPI/OICP = protocolos de intercambio
entre operadores; NAP = Punto de Acceso Nacional (reglamento AFIR de la UE); CDC = captura de cambios; keyframe = estado completo del día.

## 10. Operación avanzada (añadido 2026-12-05)
- **Enfriamiento ante 429 (solo REVE):** tras un 429 se escribe `state/cooldown_es_reve.json` y ninguna ejecución vuelve a llamar hasta la hora siguiente (+1 min). Máx. 3 ejecuciones/hora de REVE (`check_budget`). Borrar ese fichero del dataset solo si Red Eléctrica confirma que el límite se reinició.
- **Keyframe rechazado por recuento bajo:** `PartialFeedError` ("keyframe parcial") si el primer ciclo del día trae < 50 % de los EVSE de ayer. Si la fuente cambió de verdad: ejecutar `dynamic-15min` a mano con `force_keyframe` marcado (o `FORCE_KEYFRAME=1` en local).
- **Captura:** `dynamic.yml` = cron `2,32 * * * *`, 4 ciclos (14 min entre ellos, ~48 min) por ejecución: una en curso y otra en cola dan captura casi continua. Grupos de concurrencia: `datalogger` (dinámico), `datalogger-daily`, `datalogger-reve`, `datalogger-slow` (Alemania), `pages`. GitHub conserva UNA ejecución pendiente por grupo: no compartir grupo entre procesos largos y capturas.
- **Tests aislados:** `tests/conftest.py` limpia credenciales y bloquea la red. `tests/test_workflows.py` valida YAML, SHA y secretos; `tests/test_site.py` valida CSP y contraste.


## 11. Ronda 2026-12-05 (resumen operativo)
- `confirm_missing`: tombstone solo tras dos barridos consecutivos sin el EVSE (REVE, Alemania).
- Disparo manual: `force_keyframe` y `sources` en `workflow_dispatch`.
- Perfil horario con `age_min`; el patrón semanal ignora celdas con más de 120 min de antigüedad.
- La web versiona sus recursos con `?v=<hash>` (lo genera `jobs/build_site.py`).
- Estados con forma además de color (círculo/cuadrado/rombo/anillo).

## 12. Estructura de la web (2026-12-06)
- `site/index.html`: 5 pestañas (`#resumen`, `#mapa`, `#evolucion`, `#calidad`, `#datos`), cada una un `section.block[role=tabpanel]` con subapartados `h3.subsec`. La barra `.toc` es el `tablist`. Si añades una pestaña, añádela en `TABS` de `app.js`, en la barra y en `test_pestanas_accesibles_enlazan_con_paneles_existentes`. Un panel oculto no mide su tamaño: si metes algo que necesite medirse (como el mapa) redimensiónalo en `showTab`.
- `site/app.js`: cada bloque pinta en su contenedor por id; un test comprueba que todos los ids existen en el HTML.
- Prueba en navegador real: Playwright con Chrome instalado (no está en `requirements.txt`; se instala aparte, `pip install playwright`), servidor local sobre `site/` con `data/*.json` copiados de la web publicada.

## 13. Idiomas de la web (2026-12-06)
- `site/i18n.js` contiene todo lo traducible. Los textos **en español de los elementos del HTML** viven en el propio HTML (respaldo sin JS); cada elemento lleva `data-i18n="clave"` (o `data-i18n-html` si contiene enlaces o negritas, o `data-i18n-attr="aria-label=clave"` para atributos). La traducción al inglés está en `T.en`. Los textos que genera `app.js` usan `tt("clave", ...)` y están en `T.es` y `T.en`.
- **Añadir un texto:** ponle `data-i18n` en el HTML y añade la clave a `T.en`; si lo genera JS, añádela a `T.es` y `T.en`. Un test falla si falta alguna clave.
- **Añadir un idioma:** añade `LANGS`, `LOC`, `IDX`, un `T.<código>` con las mismas claves que `T.en`, un tercer elemento en cada lista de `SRC_ROWS` (nombre, fuente, licencia) y una bandera SVG en `FLAGS` (el menú se construye solo desde `LANGS`). Hoy: es, en, fr.
- Los nombres de las fuentes se traducen por su id (`src.<id>`); `build_site.py` sigue entregando el nombre en español como respaldo.
- La tabla de fuentes y licencias (`SRC_ROWS`) se ordena sola alfabéticamente según el idioma activo.
- Los CSV mantienen sus cabeceras en español (formato estable para quien ya los use).
- **Dónde va cada cosa (2026-12-06):** la página principal solo lleva datos y gráficas; fuentes, licencias, definiciones y limitaciones van en `metodologia.html` (la tabla de fuentes se genera desde `SRC_ROWS`). El pie de `index.html` es un único párrafo de atribuciones; no vuelvas a poner tablas ni notas largas ahí.

## 14. Alertas y pruebas de navegador (2026-12-06)
- **Alertas:** `jobs/alerts.py` (en `site.yml`) mantiene un issue `alerta-datos`; mira ahí antes que en los logs. Umbral en `MAX_STALE_MIN`.
- **Pruebas de navegador:** `tests/e2e/` (marcadas `e2e`). En local: `pip install playwright pytest` y `E2E_CHANNEL=chrome python -m pytest tests/e2e` (usa el Chrome instalado); en CI corre el trabajo `e2e`. Si cambias la web y una prueba falla, o la prueba está desfasada o hay una regresión: mira primero cuál. Los datos de ejemplo están en `tests/e2e/fixtures/web_data` (no se puede llamar `data`: `.gitignore` ignora esas carpetas) (copia reducida de los JSON publicados).
- **Estado en la URL (2026-12-06):** `syncUrl()` / `applyUrlState()` en `app.js`. Si añades un filtro o control que deba compartirse, añade su parámetro en las dos funciones (con validación) y una prueba en `tests/e2e`. Ojo: `syncUrl` reescribe la URL desde el arranque; lo que se lea de la URL (como `URL_VIEW`) debe leerse una sola vez antes.

## 15. GitHub: configuración y operación (2026-12-07)
- **Cuentas `gh`** (instalado en `~/bin` del usuario, en su PATH): `POLiMAITE` (activa por defecto; aquí vive el proyecto) y `PolMestrichPalau`. `gh auth status` dice cuál está activa; `gh auth switch --user X` cambia. No se toca la otra cuenta sin que el propietario lo pida.
- **Ajustes aplicados:** secret scanning + push protection, alertas y seguridad de Dependabot, `main` sin force-push ni borrado (sin PR obligatorio), SHA pinning obligatorio en Actions, permisos por defecto de los workflows en solo lectura. Secretos: `HF_REPO`, `HF_TOKEN`, `REVE_API_KEY`, `_2`, `_3` (futuros: `KR_API_KEY`, `UK_*_TOKEN`).
- **Comandos útiles:** `gh run list --workflow reve`, `gh run view <id> --log` (logs completos), `gh workflow run uk -f layer=dynamic`, `gh secret set KR_API_KEY`. Los PR de Dependabot suben acciones a versiones mayores: revisar el CI de cada uno antes de fusionar (los que cambian acciones de Pages solo se prueban lanzando `publish-site`).
- **REVE y los 429:** con 2 barridos/h el 429 salió 2 veces en 24 h (20:58 y 23:58 UTC del 06-12). El enfriamiento funciona (el siguiente ciclo salió bien). Si pasan de ~3/día, bajar a 1 barrido/h. El límite global de REVE sigue sin declararse.
