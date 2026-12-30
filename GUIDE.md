# Guía del proyecto (documento vivo)

> Última actualización: 2026-12-16. **Para el traspaso completo (estado, decisiones, trampas, pendientes con dueño) lee `docs/HANDOFF.md`.** Si cambias algo, actualiza este documento y `docs/CHANGELOG.md`.

## 1. Objetivo
Recolectar, normalizar y guardar **datos históricos de puntos de recarga de vehículos eléctricos** (España y Europa) para:
1. **Estudio académico publicable**: disponibilidad y ocupación (horas, días, estacionalidad), precios y horas baratas,
   cobertura territorial, fiabilidad por operador, cruce con precio de la electricidad y clima.
2. **Base para productos futuros**: mapas, recomendador de dónde/cuándo cargar, predicción de ocupación.

Autores: Pol Mestrich Palau y Maria Teresa Sellart Garcia (cuenta de GitHub `POLiMAITE`). Quieren que funcione **sin tener el PC encendido**, gratis y sin tarjeta; la publicación será con los datos obtenidos y, por ahora, ni datos ni software se comparten (repositorio público sin licencia, datos privados).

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
- `.github/workflows/`: la producción (tabla completa con cron y propósito en `docs/HANDOFF.md` §4): `dynamic` (4 capturas por ejecución), `reve` (2 barridos por ejecución), `dynamic-slow`/`static-slow` (Alemania), `daily`, `site` (publica la web, alertas), `ci` (unitarios + navegador), `keepalive`, `uk` (pausado) y `kr` (manual). **El cron de GitHub es poco fiable** (~1 ejecución/hora en los de cron frecuente): ver `docs/EXTERNAL_TRIGGER.md`.
- `site/`: la web (index, metodología, `i18n.js` es/en/fr). `tools/`: utilidades de operación. `tests/` (unitarios y `tests/e2e`).
- `probes/`: scripts de inspección usados al descubrir fuentes (histórico del proceso; la salida va a `probes/out/`, ignorada).

## 3. Modelo de datos (ver `DATA_DICTIONARY.md` para el detalle)
- **Estados normalizados:** UNKNOWN 0, AVAILABLE 1, OCCUPIED 2, OUT_OF_ORDER 3, RESERVED 4, **CHARGING 5**. Siempre se guarda
  también `status_raw`.
- **Dinámico = CDC (cambios) + keyframe diario.** Primer ciclo de cada día UTC: `keyframe.parquet` (estado completo). Resto:
  `events_HHMMSS.parquet` solo con EVSE que cambiaron; la compactación nocturna los une en `events.parquet`.
  Un hueco solo significa «sin cambios» si `ingestion_runs` muestra una ejecución correcta en esa ventana.
- **Estático y tarifas:** se escriben solo cuando cambia el contenido (hash). `first_seen/last_seen` se derivan comparando capturas.
- **Calidad:** `meta/ingestion_runs/…` con latencia, HTTP, registros, % nulos/UNKNOWN, errores.

## 4. Fuentes y estado
Tabla completa y actual (cadencia real, límites, estado) en **`docs/HANDOFF.md` §5**; verificaciones en `docs/COUNTRIES.md`.
Activas: Países Bajos, Irlanda, Finlandia, Lituania, Suiza (cada ~15 min), Alemania (parcial, cada 3 h), España/REVE (2 barridos/h, solo operativo/fuera de servicio), **Reino Unido (parcial, Eco-Movement / IONITY UK + GRIDSERVE + Shell Recharge desde 2026-12-16: 2 barridos/h + tarifas GBP; Ubitricity en pausa: su feed está vacío)** y catálogos diarios de España (DGT), Francia y **Noruega / Suecia (NOBIL API v3, CC BY 4.0)**.
Preparada sin activar: **Corea del Sur** (falta la clave de data.go.kr).
Pendientes de registro/suscripción: **Noruega/Suecia tiempo real** (stream WebSocket «NOBIL Real-time» en `data.enova.no`, independiente de la clave de catálogo de NOBIL), Austria, Alemania dinámico completo, Polonia, etc. **No existe histórico público de estado en ningún país**: hay que acumularlo desde ahora o pedirlo (`docs/EMAILS.md`).
REVE: API externa v1 (`https://www.mapareve.es/api/external/v1`, cabecera `x-api-key`): clave personal e intransferible, sin uso comercial, 5 consultas/h por consulta y límite global no declarado. Detalle en `connectors/es_reve/connector.py`.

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

## 6. Estado actual (2026-12-19)
- ✅ En producción y verde: captura de 8 fuentes en vivo (NL, IE, FI, LT, CH cada ~15 min (**CH migrada el 2026-12-19 a la API OCPI 2.3 del BFE; ahora distingue `CHARGING`**); DE cada 3 h; ES/REVE 2 barridos/h; **RU `uk_ocpi` con Eco-Movement / IONITY UK, GRIDSERVE y, desde 2026-12-16, Shell Recharge (269 ubicaciones, 1.404 EVSE, `auth: bearer`), sumando 4.794 EVSE y 319 tarifas GBP**, 2 barridos/h + tarifas GBP) y catálogos diarios de ES (DGT), FR, **NO (`no_nobil`, ~34,3k EVSE)** y **SE (`se_nobil`, ~66,9k EVSE)**. Web publicada en 3 idiomas con 0 violaciones de accesibilidad, CI con tests unitarios (140+) y de navegador (14), alertas por issue, saneación de secretos y GitHub endurecido.
- ⚠️ Suiza: el feed OICP antiguo se vació el 2026-12-18 (~29 h sin captura hasta la migración). Ruptura de serie y hueco documentados en `docs/CHANGELOG.md` (2026-12-19). Tras el despliegue hay que lanzar UNA vez `gh workflow run dynamic.yml -f force_keyframe=true -f sources=ch_ichtanke` y comprobar que `ch_ichtanke` vuelve a `ok` en `python -m tools.health`.
- ✅ Reino Unido: desde 2026-12-19 `uk_ocpi` cuenta su presupuesto 4/h por (fuente, capa) (`budget_per_layer`); antes las tarifas diarias se perdían por chocar con los barridos dinámicos. Comprobar en los próximos días que `uk_ocpi/tariffs` vuelve a capturarse a diario.
- ✅ Francia (`fr_irve`, 2026-12-22): catálogo consolidado nuevo y estado en vivo de ~125.000 puntos (parte del catálogo; >7 días sin actualizar = `UNKNOWN`).
- ✅ Luxemburgo (`lu_chargy`, 2026-12-22): red Chargy, ~1.900 conectores, catálogo y estado en vivo (CC0, sin clave).
- ✅ Austria (`at_econtrol`, 2026-12-22): ~43.000 puntos, catálogo y estado cada 30 min (workflow `at`).
- ✅ Polonia (`pl_eipa`, 2026-12-22): ~15.000 puntos en el dataset privado (workflow `pl`). **No se publica en la web hasta aclarar la licencia con UDT.**
- ✅ Portugal (`pt_mobie`, 2026-12-22): ~20.000 puntos de MOBI.E, catálogo y estado cada 30 min (workflow `pt`). **No se publica hasta confirmar la licencia (nap@imt-ip.pt).**
- ✅ Dinamarca, solo Spirii (`dk_spirii`, 2026-12-22): catálogo y estado cada 30 min (workflow `dk`). No representa todo el país. **No se publica hasta confirmar la licencia.**
- ⏳ Ubitricity (`uk_ubitricity`, 2026-12-22): conector listo, **sin capturas**: el feed devuelve 0 ubicaciones y 0 tarifas; programación en pausa en `ubitricity.yml`.
- Pendiente: guardar los precios de Austria y Polonia; vigilar el espacio en Hugging Face y los 429 de EIPA la primera semana; comprobar de vez en cuando si Ubitricity vuelve a dar datos (`gh workflow run ubitricity.yml -f dry_run=true`) y entonces reactivar la programación.
- ℹ️ Copia de seguridad: `python -m jobs.backup` ya verifica integridad y lectura (ver `docs/BACKUP.md`); falta el destino offsite cifrado y la tarea programada (propietario).
- ⏳ Corea (`kr_ev`) preparada sin clave; `char.gy` desactivado en `uk_ocpi/feeds.yaml` (403 a IP de GitHub); **Ubitricity** con conector propio y en pausa (feed vacío el 22/12/2026). Tiempo real de Noruega/Suecia requiere suscripción aparte en `data.enova.no` («NOBIL Real-time», WebSockets).
- ⏳ Pendientes del propietario: ver `docs/HANDOFF.md` §12 (clave de Corea, suscripción Enova Real-time, más operadores RU, disparador externo, licencias NL/FI, DOI, decisiones sobre CSV, licencia y PR de Dependabot).
- ⚠️ Claves de Cloudflare pegadas en chats antiguos: deben revocarse (ya no se usan). También recordar rotar claves pegadas en chats si procede.

- ✅ Auditoría integral del 2026-12-29 (`docs/AUDIT_2026-12-29.md`): corregidos los 7 hallazgos de prioridad alta, M1 y M3.
- ⚠️ Shell Recharge (Reino Unido) estuvo congelado del 2026-12-23 08:01 al 2026-12-29 16:10 UTC: excluir ese tramo del análisis (`DATA_DICTIONARY.md`).
- ℹ️ **Ubitricity vuelve a estar disponible**: llega por la cuenta de Shell (12.900 ubicaciones en total, 13 páginas con `limit=1000`). `uk_ubitricity` sigue en pausa: activarla es decisión del propietario.

## 7. Pendientes / backlog
Alemania (M2 de `docs/AUDIT_2026-12-29.md`) quedó resuelta y comprobada en producción el 2026-12-30. Las cifras, el gráfico, los filtros y la carga de la web (M6–M11) se corrigieron el mismo día. **Siguiente:** los hallazgos pendientes de esa auditoría: seguridad (S1–S8), M4, M5, el peso de `points.json` (M12) y los de prioridad baja (orden en su sección 8).
Lista priorizada y con dueño en **`docs/HANDOFF.md` §12**. Resumen: vigilar REVE (429; 8 de 10 fallos en ~48 h son 429 reales de la API, que no se reintentan); presupuesto por (fuente, capa) para REVE/Corea (UK ya lo tiene); normalizar el IVA de las tarifas de Suiza (precios OCPI sin IVA, `vat` en `elements_json`); aislar fallos por feed en el Reino Unido; perfil por estación y ficha por país;
estimaciones (kW/consumo) siempre marcadas como **estimación, no medida**; más fuentes en vivo; análisis y artículo; migrar la captura a un *runner* propio solo si algún día se quiere el repositorio privado.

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
- **Pruebas de navegador:** `tests/e2e/` (marcadas `e2e`). En local: `pip install playwright pytest` (si el entorno se creó con `uv` y no tiene `pip`: `uv pip install --python .venv/Scripts/python.exe playwright`) y `E2E_CHANNEL=chrome python -m pytest tests/e2e` (usa el Chrome instalado); en CI corre el trabajo `e2e`. Si cambias la web y una prueba falla, o la prueba está desfasada o hay una regresión: mira primero cuál. Los datos de ejemplo están en `tests/e2e/fixtures/web_data` (no se puede llamar `data`: `.gitignore` ignora esas carpetas) (copia reducida de los JSON publicados).
- **Estado en la URL (2026-12-06):** `syncUrl()` / `applyUrlState()` en `app.js`. Si añades un filtro o control que deba compartirse, añade su parámetro en las dos funciones (con validación) y una prueba en `tests/e2e`. Ojo: `syncUrl` reescribe la URL desde el arranque; lo que se lea de la URL (como `URL_VIEW`) debe leerse una sola vez antes.

## 15. GitHub: configuración y operación (2026-12-07)
- **Cuentas `gh`** (instalado en `~/bin` del usuario, en su PATH): `POLiMAITE` (activa por defecto; aquí vive el proyecto) y la cuenta personal del propietario. `gh auth status` dice cuál está activa; `gh auth switch --user X` cambia. No se toca la otra cuenta sin que el propietario lo pida.
- **Ajustes aplicados:** secret scanning + push protection, alertas y seguridad de Dependabot, `main` sin force-push ni borrado (sin PR obligatorio), SHA pinning obligatorio en Actions, permisos por defecto de los workflows en solo lectura. Secretos: `HF_REPO`, `HF_TOKEN`, `REVE_API_KEY`, `_2`, `_3` (futuros: `KR_API_KEY`, `UK_*_TOKEN`).
- **Comandos útiles:** `gh run list --workflow reve`, `gh run view <id> --log` (logs completos), `gh workflow run uk -f layer=dynamic`, `gh secret set KR_API_KEY`. Los PR de Dependabot suben acciones a versiones mayores: revisar el CI de cada uno antes de fusionar (los que cambian acciones de Pages solo se prueban lanzando `publish-site`).
- **REVE y los 429:** con 2 barridos/h el 429 salió 2 veces en 24 h (20:58 y 23:58 UTC del 06-12). El enfriamiento funciona (el siguiente ciclo salió bien). Si pasan de ~3/día, bajar a 1 barrido/h. El límite global de REVE sigue sin declararse.
