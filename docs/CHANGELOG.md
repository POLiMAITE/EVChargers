# Changelog (más reciente arriba)

## 2026-12-30 (web: cifras, gráfico, filtros y carga; M6–M11 de la auditoría)
- **Las cifras suman (M6):** tarjetas y tabla usan un único reparto (`split()` en `site/app.js`). En las fuentes con ocupación, los puntos «en servicio» sin ocupación conocida cuentan como «Desconocido», con una nota que dice cuántos son (Francia: 572 de 126.970 el 30/12). El CSV rellena `operativos_pct` también en esas fuentes. Los datos guardados y `summary.counts` no cambian.
- **Recuadro del gráfico (M7):** cada serie enseña su última captura en ese instante (margen de 10 min), nunca una posterior; «—» si aún no hay o si pasó más de 1,5 veces su cadencia; si es de otra hora, la indica («· 08:50»). Decimales con coma en español y francés. En el móvil sale debajo del gráfico: antes lo tapaba la cabecera.
- **Leyenda (M8):** las muestras repiten el trazo real de la línea. Francia pasa de un verde casi igual al de Finlandia a azul marino (blanco en el tema oscuro).
- **Filtro de país (M9):** se guarda el `id` de la fuente y no su posición; los filtros se redibujan al actualizar sin perder el foco del teclado y, si la fuente deja de publicarse, vuelve a «Todos».
- **Carga (M10):** `build_site` escribe además `points.<hash>.json` y `series.<hash>.json`, y `summary.files` dice cuáles son los de esa publicación. La web los pide por ese nombre, reintenta dos veces si han cambiado entre medias y, si algo falla al dibujar, muestra el aviso con el botón de reintentar. Se conservan los nombres fijos para las pestañas ya abiertas.
- **M12, en parte:** un fichero con el mismo nombre no se vuelve a descargar. El tamaño de `points.json` sigue igual.
- **Cobertura media (M11):** cada día cuenta como máximo lo esperado. Países Bajos pasa del 99,7 % al 95,3 %.
- 10 casos de navegador nuevos (24 en total) y 2 unitarias (257). Las nuevas se pasaron también contra la web anterior: fallan 7 de las 8 de M6–M11; la otra cubre un aviso que ya funcionaba. Revisado a mano con los datos publicados, en escritorio y móvil, claro y oscuro.

## 2026-12-29 (Alemania: solo cambios de día y barrido completo de madrugada; M2 de la auditoría)
- **Causa:** cada captura pedía las ~135 páginas de `/locations`. Las descargas suman unos 12 min; el resto eran pausas y esperas por 429, más largas de día, y a los 100 min se descartaba todo (el 29/12 a las 13:26 UTC, con cerca del 95 % ya bajado).
- **Cambio (`connectors/de_mobidata`):** barrido completo una vez al día entre las 0 y las 6 h UTC; el resto de capturas piden solo los puntos modificados desde el barrido anterior (`/evses?modified_since`, 1.000 por página, ~60 páginas para 3 h) y los aplican sobre el estado guardado.
- **Protecciones:** sin un barrido completo en 48 h la captura falla en vez de seguir heredando estado; cero cambios o menos del 99,5 % de lo anunciado es un error; si falla el completo de madrugada se guardan los cambios con aviso; el cursor solo avanza si la captura se escribe (`Fetched.state`, nuevo). `FORCE_KEYFRAME=1` obliga a un barrido completo.
- **Plazo:** 150 min por captura de estado (antes 100) y 175 en `dynamic-slow.yml` (antes 120). El peor día medido (28/12) la API sirvió una página cada 97 s: caben unas 92.
- **Efecto en los datos:** un punto retirado se detecta en el siguiente barrido completo (hasta 24 h, 48 h como máximo), no a las 3–6 h. La serie no cambia de definición: en los puntos que publican varias fuentes se sigue usando el mismo registro (`state/de_mobidata_dups.json`).
- **Verificado con la API real en local** (5 operadores, 20.323 puntos): tras dos capturas de cambios encadenadas, el estado coincide con un barrido completo salvo 568 puntos, todos modificados después de empezar la captura; 0 sin explicar. En los tres operadores grandes, los 303 puntos que cambiaron de estado (de 10.796) tenían `modified_at` posterior. Los cambios de 3 h de todos los operadores: 60.193 puntos en 18 min, de noche y con dos clientes a la vez.
- 12 pruebas unitarias nuevas (255 en total). La primera ejecución tras el despliegue hace un barrido completo sea la hora que sea.
- **En producción (`34a18e3`, CI en verde):** primera captura el 2026-12-30 a las 01:28 UTC, barrido completo correcto con 150.235 puntos en 85 min, más de lo visto hasta entonces de madrugada (26–64). El plazo del barrido completo con alternativa sube por eso de 75 a 100 min. Las cuatro siguientes, de solo cambios, también correctas el 30/12: 04:17 (104.003 puntos, 32 min), 07:35 (65.236, 15 min) y, en la franja que fallaba, 10:07 (73.115, 80 min) y 13:23 UTC (81.406, 65 min). A esos ritmos (65 y 48 s por página), un barrido completo habría necesitado unos 146 y 107 min: con el método y el plazo anteriores se habrían perdido las dos.
- Nota: `uk_ubitricity` (en pausa) guarda su cursor antes de que se escriba la captura; pasarlo a `Fetched.state` antes de activarlo.

## 2026-12-29 (correcciones de datos y alertas de la auditoría)
- **Datos afectados: Shell Recharge (`uk_ocpi`), del 2026-12-23 08:01 UTC al 2026-12-29 16:10 UTC.** Sus 1.416 EVSE conservaron el último estado sin que nadie respondiera. **Hay que excluirlos del análisis en ese tramo** (ver `DATA_DICTIONARY.md`).
- Shell, causa y arreglo: su cuenta devuelve desde el 23/12 también Ubitricity (12.900 ubicaciones, 129 páginas) y siempre acababa en 429. Ahora `limit: 1000` (13 páginas) y `operators: ["Shell Recharge"]`, para no romper la serie. Captura real en local: 4.882 EVSE, igual que antes de la caída.
- El estado heredado de un operador caído **caduca a las 3 h**: pasa a `UNKNOWN` con `status_raw="__STALE__"`. La web indica el operador en la tarjeta y a las 4 h se abre la alerta.
- Catálogo y tarifas británicos: si un operador falla, se conservan sus filas anteriores (con su `capture_date`) y se actualizan los demás.
- Alertas: `uk_ocpi` ya no se oculta al quedarse sin datos, así que su alerta no se cierra sola. Polonia, Portugal y Dinamarca se vigilan sin publicarse (`summary.watched`) y tienen perfil horario.
- Web: si ninguna fuente en vivo tiene datos no se publica y queda la versión anterior; un token de Hugging Face sin acceso es un error y no un almacén vacío; un catálogo de REVE corrupto ya no tumba las demás fuentes.
- `jobs.context`: 3 intentos por petición (antes 12), tope de 12 min por bloque y clima antes que precios. Pide desde el primer día incompleto de los últimos 30 y fusiona con lo guardado.
- `at`, `pl`, `pt` y `dk`: una ejecución por hora con 2 capturas separadas 25 min, como `uk`.
- 23 pruebas unitarias nuevas (243 en total).
- **Verificado en producción el mismo día** (`c61dba4`): CI y `publish-site` en verde; Shell responde desde las 16:10 UTC y `uk_ocpi` completo, sin operadores caídos, a las 17:10 y 17:37; `at`, `pl`, `pt` y `dk` correctos con el nuevo ritmo. Eco-Movement tuvo un 429 aislado a las 16:10 (el único en las ~50 capturas revisadas). Falta ver `daily` (03:30 UTC) con `jobs.context` y la API real de precios.

## 2026-12-29 (auditoría integral)
- Nuevo informe `docs/AUDIT_2026-12-29.md`: datos, workflows, web, gráficos, seguridad y documentación. Solo diagnóstico; las correcciones van en la entrada de arriba.
- Lo más importante: un operador británico caído conserva su último estado sin límite; la alerta de `uk_ocpi` se cierra sola tras unos 2 días de avería; un token de Hugging Face sin acceso publicaría una web vacía; el proceso diario se cuelga con los precios; Austria captura el 58 % de lo previsto.
- Comprobado: 220 pruebas unitarias, 14 de navegador (en CI), `pip-audit` sin vulnerabilidades conocidas, sin claves en el historial y 0 fallos de axe en escritorio.

## 2026-12-22 (Portugal y Dinamarca)
- Nuevo conector `pt_mobie` (red MOBI.E, NAP de Portugal, DATEX II, sin clave): ~20.000 puntos, catálogo diario y estado cada 30 min (workflow `pt`). `evse_id` = `<estación>/<punto>` porque el id del punto se repite entre sitios.
- Nuevo conector `dk_spirii` (feed AFIR de Spirii, sin clave): solo los puntos de Spirii, **no es todo Dinamarca**; se pide operador a operador (tope de 1000 ubicaciones por petición). Workflow `dk`.
- Ninguno se publica en la web hasta confirmar la licencia. Sus precios no se guardan todavía.

## 2026-12-22 (Austria, Polonia y Ubitricity)
- `at_econtrol`: DATEX II nacional (catálogo ~230 MB, estado ~90 MB), workflow `at.yml` cada 30 min. Prueba real: 42.878 puntos, 944 cambios en 10 min, ~2-3 MB/día almacenados. No se guardan los datos de contacto de operadores.
- `pl_eipa`: exportación de lector de EIPA, workflow `pl.yml`. Prueba real: 15.287 puntos de catálogo y 15.459 con estado. Sin licencia declarada: se recoge pero no se publica en la web.
- `uk_ubitricity`: fuente aparte con cambios por `date_from` y barrido completo diario (`ubitricity.yml`). **Sin capturas:** en la prueba el feed respondió 200 con 0 ubicaciones y 0 tarifas (el 16/12 daba 12.630 y 8), así que la programación queda en pausa. Un barrido completo vacío ya no anota la marca de sincronización.

## 2026-12-22 (Luxemburgo: red Chargy)
- Fuente nueva `lu_chargy` (catálogo + estado): KML público de data.public.lu (CC0). La URL, que lleva una clave pública, se descubre en cada ejecución y no se guarda en el repositorio.
- Captura local real: 1.917 conectores, 0 inválidos. Una segunda petición inmediata puede recibir un 429 (se reintenta con espera).
- Web: fuente, atribución y ciudades; 13 estilos de serie (antes 10).

## 2026-12-22 (Francia: catálogo nuevo y estado en vivo)
- `fr_irve` pasa a las consolidaciones de `transport.data.gouv.fr` (la base antigua de data.gouv.fr deja de actualizarse el 2027-01-01): catálogo en streaming (182.294 puntos) y **estado en vivo** (125.667 puntos) cada ~15 min.
- Estado: `status_raw` = `etat_pdc|occupation_pdc`; lo que lleva más de 7 días sin actualizarse es `UNKNOWN` (~19 %); no distingue «cargando».
- Web: Francia cuenta como fuente en vivo; los puntos sin estado siguen en el mapa como «sin datos en vivo» (`PARTIAL_LIVE`). Tests en `tests/test_fr.py`.

## 2026-12-22 (Fuentes sin correo: Austria y Polonia ya accesibles; Francia en vivo y Luxemburgo; aviso de Francia)
Sondas de **una petición por fichero** (nada en bucle, sin implementar todavía):
- **Austria — corrige lo dicho antes (no hacía falta pedir documentación):** con la clave y el `Referer` propios, `…/charge/1.0/datex2/v3.5/energy-infrastructure-table-publication` (catálogo, 233 MB de XML) y `…-status-publication` (estado, 92 MB) devuelven todo el país: **42.878 puntos**, estados `available` 31.730, `charging` 4.872, `unknown` 2.799, `inoperative` 1.589, `outOfOrder` 1.502, `blocked` 372; **100 % de los ids de estado casan con el catálogo**; incluye precios. Rutas vistas en el proyecto público ev-map. Exige streaming y workflow propio. Atribución: «Datenquelle: E-Control».
- **Polonia — también corrige lo anterior:** `PL_EIPA_TOKEN` **ya es la clave de exportación de lector** (`/reader/export-data/{dynamic,point,…}/{clave}`, registro por formulario en `eipa.udt.gov.pl/reader/register`): **15.459 puntos**, `dynamic` casa al 100 % con `point`, `status={availability,status,ts}` y precios. La licencia **no consta** en la página de documentación: confirmarla antes de publicar agregados. Límite de descargas por hora (cifra no publicada). No usar la clave del mapa oficial que circula en repos de terceros.
- **Francia (URGENTE):** `fr_irve` descarga la base **antigua** de data.gouv.fr, que según `transport.data.gouv.fr` **no se actualizará a partir del 2027-01-01**. Sustituta (Licence Ouverte 2.0): estático `transport.data.gouv.fr/resources/84013/download` (131 MB, 182.296 puntos, mismas columnas + coordenadas consolidadas) y **estado en vivo** `…/resources/84098/download` (10 MB, 142.050 filas, 125.645 puntos; `libre` 101k, `occupe` 22k; sin distinción de carga; frescura desigual: 23k actualizados en la última hora, 78k en 24 h).
- **Luxemburgo:** KML de Chargy en data.public.lu (CC0): 526 estaciones, **1.917 conectores con estado** (`AVAILABLE`, `CHARGING`, `OFFLINE`, `SUSPENDED_EV`, `FAULT`…). La URL lleva una clave pública en la query: descubrirla en cada ejecución desde la API del portal, no escribirla en el repo.
- **Sin vía confirmada:** Mobilithek (Alemania en vivo) pide cuenta y quizá aprobación de la organización (fuentes secundarias); Eslovenia (nap.si), Bélgica y Dinamarca sin formulario verificado. Los borradores de correo a E-Control y UDT ya no son necesarios.

## 2026-12-22 (Alemania: captura atascada hasta el timeout de 2 h)
- **Incidente:** la ejecución `dynamic-slow` del 2026-12-22 13:26 superó el máximo de 120 min y GitHub la canceló **sin registrar nada** en `ingestion_runs` (normal: 40–50 min; ya había habido una de 116 min). Alemania quedó ~5 h sin captura.
- **Cambio:** `connectors/de_mobidata` tiene un plazo interno de **100 min** por barrido: al superarlo lanza `TimeoutError` (queda `ok=False` en `ingestion_runs`, sin escribir datos parciales) y ahora imprime el progreso por fuente (ubicaciones y segundos) para saber dónde se atasca. Causa raíz [sin determinar]: con la traza nueva se verá si es el límite de uso (429) o una fuente concreta. Test en `tests/test_audit.py`.

## 2026-12-22 (Web: series indistinguibles y salto al cargar en móvil)
- **Gráfica «Evolución»:** con 8 fuentes en vivo, color y trazo se asignaban con `índice % 7`, así que **Reino Unido repetía el estilo de Países Bajos** (dos líneas azules continuas). Ahora hay 10 combinaciones (colores `--c8`–`--c10` en claro y oscuro, contraste ≥ 3:1, y trazos nuevos).
- **Carga en móvil:** al entrar sin `#` se añadía `#resumen` a la URL y el navegador saltaba a la sección, tapando el título (scroll 61 px). Ya no se añade el `#` en la carga inicial y los enlaces compartidos a una pestaña empiezan arriba.
- Verificado en navegador con los datos publicados (7 líneas visibles, 7 estilos distintos; scroll 0); `axe` sobre la web publicada: 0 violaciones, sin errores JS en 3 idiomas × escritorio/móvil. Tests: 2 nuevos en `tests/test_site.py`.

## 2026-12-22 (Suiza: el catálogo de la API del BFE crece y el conector fallaba en algunos ciclos)
- **Incidente (2026-12-21 ~15:46 → 2026-12-22 ~16:00 UTC):** 7 de 28 ejecuciones de `dynamic-15min` con fallo de `ch_ichtanke` (75 de 92 capturas correctas en 24 h; stale máximo ~1 h; sin pérdida de datos ya guardados). Dos causas: (1) el catálogo pasó de 11.924 a **18.487 EVSE** (4.632 → 10.229 ubicaciones) al conectarse más operadores al BFE y la cobertura de estado (67 %) bajó del umbral del 70 %, que dependía del tamaño del catálogo; (2) con más actualizaciones por hora el cursor `date_from` (con solape de 1 h) retrocedía y se agotaban las 12 páginas.
- **Cambio:** solape del cursor de **1 h → 5 min** (el feed va ordenado por recepción y `last_updated ≤ recepción`, así que `max(last_updated)` no salta registros), tope de 20 páginas, y `MIN_COVERAGE` 0,7 → 0,3 como simple cordura (la protección frente a feeds parciales es la del CDC: 50 % del estado anterior). Verificado con la API real: 15.262 EVSE con estado (83 % del catálogo) en 18 s. Tests nuevos (cursor con >5000 actualizaciones/hora, cobertura baja por operadores sin tiempo real).
- **Efecto en la serie:** `evse_total` de Suiza sube de ~10k a ~15k de un día para otro por operadores nuevos, no por nueva infraestructura: no comparar recuentos entre fechas sin tenerlo en cuenta (ver `docs/DATA_EVENTS.md`).

## 2026-12-21 (Austria: documentación no accesible; borradores de correo; verificaciones pendientes)
- **Austria:** la interfaz Swagger y la OpenAPI **no son accesibles ni con `Apikey` + `Referer`** (la pasarela devuelve su 401 genérico; un navegador tampoco puede enviar esas cabeceras). La página de la cuenta en `admin.ladestellen.at` solo muestra la clave y el dominio autorizado (`polimaite.github.io`, que coincide con el `Referer` de la sonda). El correo de registro (que según E-Control trae la documentación) no está en el buzón de la universidad. **Siguiente paso:** pedir la documentación a E-Control (borrador creado en Outlook, `support@ladestellen.at`, dirección tomada de un resultado de búsqueda: confirmarla en su web) o buscar el correo de registro en el buzón con el que se registró.
- **Borradores en Outlook (sin enviar):** E-Control (documentación y paginación), UDT/EIPA Polonia (`eipa@udt.gov.pl`) y Eco-Movement Bélgica (`sales@eco-movement.com`). Rellenar `[UNIVERSITY / CENTRE]` y `[CONTACT]` antes de enviar. El correo A (Via Lietuva) no tiene destinatario conocido: usar el formulario de `ev.vialietuva.lt` con el texto de `docs/EMAILS.md`.
- **Verificar al terminar (producción):** (1) ciclo manual `dynamic.yml` run 50784851585 con `huggingface-hub` 2.8.0; (2) `static-slow` lanzado el 2026-12-21: `[de_bnetza/static] ok=True` con ~214k filas y que `de_mobidata` siga bien.

## 2026-12-21 (Alemania: catálogo completo del registro de la Bundesnetzagentur, `de_bnetza`)
- **Nuevo conector `de_bnetza`** (solo estático): descubre el CSV más reciente en `bundesnetzagentur.de/ladeinfrastruktur` (si la página falla, prueba fechas hacia atrás con `HEAD`), lo descarga en **streaming** y lo parsea (UTF-8 con BOM, `;`, decimales con coma, bloque de metadatos previo; falla con error claro si cambia la cabecera). Captura real local: **214.485 puntos de carga** en 25 s (57.656 DC, 156.829 AC; 77.234 con EVSE-ID real; 2.176 duplicados y 2 coordenadas inválidas descartados por `clean_static`). Unidad, identificadores y limitaciones en `DATA_DICTIONARY.md`.
- **`core.http.stream_to_file`** (nuevo, regla del proyecto para ficheros > 20 MB): descarga por trozos con tope de bytes, reintentos ante 429/5xx/red, errores sin query en la URL.
- **Operación:** `slow=True`; lo ejecuta `static-slow.yml` (semanal) junto a `de_mobidata`. **No se muestra en la web** (se solapa con `de_mobidata`, que sí tiene estado en vivo): queda en el dataset para el estudio. La licencia se da por CC BY 4.0 según la BNetzA, pero la propia página de descarga no la declara: **confirmar y citar la fuente** antes de publicar agregados.
- Tests: `tests/test_bnetza.py` (9).

## 2026-12-21 (Decisiones del propietario: REVE y Dependabot)
- **REVE:** se mantiene 2 barridos/h y se **espera la respuesta de Red Eléctrica** (correo A de `docs/EMAILS.md`); no se alternan claves ni se baja la cadencia por ahora.
- **Dependabot:** fusionados `PyYAML` 6.0.5 (#9), `moto` 5.2.7 (#7), `boto3` 1.45.0 (#10) y `huggingface-hub` (#11). Tras el *rebase* de Dependabot el PR #11 quedó en **2.8.0** (no 2.7.0): su CI (`test` + `e2e`) pasó, pero los tests usan una API falsa. **Pendiente de verificar:** el ciclo manual de `dynamic.yml` lanzado el 2026-12-21 (run 50784851585, en cola tras el programado) debe terminar en verde, con `flush` real contra Hugging Face; si falla, revertir con `git revert` del commit de #11 (fijar 2.5.0). Las acciones de GitHub (#2, #3, #4, #5) siguen sin fusionar.
- **Países candidatos (investigados, sin implementar):** catálogo completo de Alemania (Bundesnetzagentur, CSV público de ~60 MB, nombre con fecha, solo estático; exige `stream_to_file`), Austria (API ya accesible, falta paginación), Polonia, Bélgica y Dinamarca (acceso/documentación por solicitud), Open Charge Map solo como contraste (licencias mixtas por registro).

## 2026-12-21 (Dependabot: comprobación de compatibilidad, sin fusionar)
- Probadas en un entorno aislado contra el `main` actual las 4 subidas de Python: `PyYAML` 6.0.4→6.0.5 (#9), `moto` 5.2.6→5.2.7 (#7), `boto3` 1.44.18→1.45.0 (#10) y `huggingface-hub` 2.5.0→2.7.0 (#11): **192 tests en verde** (sus PR ya pasaban `test` y `e2e` contra el `main` de su fecha). El riesgo real es `huggingface-hub` (los tests usan una API falsa; solo producción ejercita `create_commit`/`list_repo_tree` reales): tras fusionarla, lanzar `dynamic.yml` a mano y vigilar. Las acciones (#2 `setup-python`, #4 `checkout`, #5 `configure-pages`, #3 `deploy-pages`) resuelven el aviso de Node 20; #2 y #4 ya ejecutan su propio CI en verde, #3 y #5 solo corren en `site.yml` (sin CI). **Nada fusionado: decisión del propietario** (`AGENTS.md`).

## 2026-12-21 (Escalado del patrón semanal: perfiles diarios compactados por mes)
- **Problema (auditoría):** `build_site` lista y descarga **todos** los `meta/daily_profile/.../profile.parquet` en cada build (cada 30 min): fuentes × días de lecturas, ~3.000 tras un año de captura.
- **Cambio:** `jobs.compact.compact_profiles` (se ejecuta con `jobs.run compact` en `daily.yml`) fusiona los perfiles de cada **mes cerrado** (último día anterior a hace 7 días) en un fichero `.../source=S/month=YYYY-MM/profile.parquet`, deduplicando por `(source, date, hour)`; idempotente y tolerante a ficheros desaparecidos (pospone). Las lecturas pasan a fuentes × (meses + días del mes en curso). `_weekly` también deduplica al leer (un día compactado y luego reescrito por `jobs.profiles --days 3` no se cuenta dos veces). Los resultados publicados no cambian (test de equivalencia en `tests/test_science.py`).

## 2026-12-21 (Austria: API descubierta; diario de eventos de datos)
- **Austria (E-Control):** la sonda `probe-at` confirma el acceso con la cabecera `Apikey` y un `Referer` (usa la URL de la web del proyecto, `AT_REFERER` lo cambia): `GET /charge/1.0/countries/AT/operators` devuelve 1.159 operadores — **incluye nombres y direcciones de personas físicas: no se almacena esa tabla** — y `GET /search?latitude&longitude` devuelve 100 estaciones con `stationStatus` agregado por estación (`stationId`, `operatorId`, `location`, `distance`…), sin paginación descubierta. Es una búsqueda por proximidad, no un volcado; las rutas `/countries/AT/stations` etc. no existen (401 de la pasarela) y la OpenAPI no se abre con la clave. **Falta:** la lista real de endpoints (documentación de la cuenta) para saber cómo paginar/barrer Austria con un coste razonable. La clave se pegó en un chat: **rotarla** (regla de `AGENTS.md`); no está en el repo (comprobado en todo el historial).
- **REVE:** se propuso alternar las 3 claves para repartir peticiones; **no se implementa** (esquiva el límite de uso, lo prohíbe `AGENTS.md` y las condiciones de la clave personal; con límite global desconocido arriesga las 3 claves a la vez). Decisión pendiente: 1 barrido/h o esperar la respuesta de Red Eléctrica.
- **`docs/DATA_EVENTS.md`:** diario de rupturas, huecos y cambios de método (cobertura 13–15/12, migración de Suiza, composición de UK, REVE, patrón semanal en hora local…) con su origen, limitaciones permanentes y checklist previo al *freeze* del estudio.

## 2026-12-19 (`tools.health` muestra los éxitos parciales)
- Los feeds caídos de `uk_ocpi` ya no ponen la ejecución en rojo (ver «Auditoría 1/6»), así que `python -m tools.health` ahora cuenta y muestra los **avisos de éxito parcial** (`ingestion_runs.error` en ejecuciones `ok`) con el último texto, y espera ~48 capturas/24 h de `uk_ocpi`. Test: `tests/test_health.py`. Revisar esta salida a diario mientras no haya alerta automática por feed.

## 2026-12-19 (CDC: keyframe no descargable; copia de seguridad verificable)
- **CDC (`core/cdc.py`):** si el keyframe del día aparece en el listado pero no se puede leer (404 transitorio, carrera con `compact`), `write_cycle`/`load_state` fallan con un error claro en vez de dar por hecho «sin keyframe» y escribir uno nuevo (los eventos anteriores se reaplicarían encima: regresión de estado). Solo se consulta el listado cuando falta el keyframe (1.ª captura del día). Test en `tests/test_guards.py`.
- **`jobs/backup.py` reescrito:** token de solo lectura (`HF_TOKEN_READ`, si no `HF_TOKEN`); copia de solo añadir; `manifest.sha256.json` (bytes, mtime, SHA-256); comprobación de superconjunto (nada desaparece; los **inmutables** `keyframe.parquet`/`events_*.parquet` no pueden cambiar de tamaño y con `--full-verify` ni de SHA; el manifiesto no absorbe una corrupción); lectura de prueba con DuckDB del keyframe más reciente; ping opcional a Healthchecks (`HEALTHCHECK_URL`, `/fail` si falla); códigos de salida 0/1/2/3. Bug cazado por los tests: DuckDB 2.0 ya no tiene `fetchone()` en relaciones. Guía de operación y de programación en Windows sin admin en `docs/BACKUP.md`. Tests: `tests/test_backup.py` (8).
- **Falta (propietario):** destino *offsite* cifrado con `restic`, `HF_TOKEN_READ`, cuenta Healthchecks y disco externo mensual.

## 2026-12-19 (Patrón semanal en hora local; sonda de Austria)
- **Patrón semanal en hora local del país** (`SOURCE_TZ`, con horario de verano): antes se agrupaba por día y hora UTC, lo que desplazaba 1–3 h los picos de uso y mezclaba invierno y verano en la misma celda. Los perfiles guardados (`meta/daily_profile/`) siguen en UTC; solo cambia la agregación de la web. `summary.weekly[fuente].tz` indica el huso. Textos de la web (es/en/fr) y de la metodología corregidos (además, la metodología aún decía que se omitía la hora 00 UTC, ya no es cierto). Tests: `tests/test_science.py` y ajuste de `test_audit.py`.
- **Austria — resultado de la sonda:** con la clave de los secretos, ninguna convención probada abre la especificación OpenAPI: cualquier cabecera `Authorization` llega al backend Spring (`/charge-backend/...`, 401 propio) y `x-api-key`/`X-Auth-Token`/`api_key`/`key` los rechaza la pasarela (401 genérico). La documentación solo está dentro de la cuenta de `admin.ladestellen.at`. **Falta del propietario:** abrir esa documentación y anotar el nombre de la cabecera/parámetro de la clave y las rutas de estaciones y estado (sin pegar la clave); con eso se escribe el conector. Se paró la sonda a propósito para no arriesgar un bloqueo.

## 2026-12-19 (RELEVO: sesión interrumpida; qué queda)
- **Hecho y subido (commits hasta `972f7e7`):** Suiza migrada a OCPI (+tarifas, `src_ts_utc`), UK aislado por feed, guarda de catálogos parciales, `flush` con reintentos, REVE (estado nulo, 5xx, 403), robustez (FI, `current_type`, LT, `build_site` por fuente, `check_stale` sin correo), validez de medidas (régimen de Suiza, cobertura, hora 00, antigüedad por cadencia), `compact` tolerante, sonda de Austria. Tests locales 179 en verde.
- **Comprobar al volver (primero):** `gh run list --limit 10` (CI del último push, `uk`/`reve` sin fallos nuevos) y el resultado del workflow manual `probe-at` (si no llegó a ejecutarse: `gh workflow run probe-at.yml`).
- **Siguiente, en orden:** (1) conector de **Austria** con la OpenAPI que imprime `probe-at` (clave `AT_ECONTROL_API_KEY` ya en GitHub); (2) vigilar `ingestion_runs.error` de `uk_ocpi` (feeds caídos ya no ponen nada en rojo); (3) enviar los correos A, B, C de `docs/EMAILS.md` (Lituania OCPI incompleta, EIPA Polonia, NAP Bélgica); (4) pendientes de la auditoría no hechos: hora local por país en el patrón semanal, `_weekly` incremental (crece con el histórico), keyframe 404 vs listado en CDC, backup 3-2-1 automático, disparador externo cron-job.org, squash del historial de HF; (5) PR de Dependabot #2/#4 (Node 20), decisión del propietario.

## 2026-12-19 (Auditoría 6/6: `compact`, países y sonda de Austria)
- **`jobs/compact.py`:** si un fichero listado ya no existe al leerlo (otro proceso lo fusionó/borró), `_merge` pospone esa fusión en vez de abortar toda la compactación con `TypeError` (y no emite borrados de ficheros inexistentes). Test en `tests/test_guards.py`.
- **Lituania OCPI 2.3.0 evaluada y descartada por ahora:** el endpoint es público y trae `evse_id` real (5.925 EVSE en 2.100 ubicaciones), pero está **incompleto** (3.344 ubicaciones según `X-Total-Count`; `limit=5000` devuelve 1.987 y la paginación solapa y se vacía en `offset`≈2100). Se mantiene el feed DATEX II. Petición de aclaración redactada en `docs/EMAILS.md` (A).
- **Austria:** `probes/at_probe.py` + workflow manual `probe-at.yml` (usa `AT_ECONTROL_API_KEY`, que solo existe en GitHub) leen la especificación OpenAPI de E-Control (solo rutas y parámetros; nunca la clave) para escribir el conector con datos reales. **Polonia** (documentación solo con cuenta de operador) y **Bélgica** (NAP de Eco-Movement, 401 sin credenciales): peticiones de acceso en `docs/EMAILS.md` (B, C).

## 2026-12-19 (Auditoría 5/6: validez de las medidas publicadas)
- **Patrón semanal de Suiza:** `CHARGING_SINCE` excluye los días anteriores al 2026-12-19 (feed OICP, `charging`=0 por falta de dato) para no mezclar regímenes en la misma celda; con ello la celda de Suiza se rellena solo con datos OCPI.
- **Antigüedad máxima por cadencia:** la web descartaba las horas con `age_min` > 120 aunque `profiles.py` admite `max(90, 1,5 × cadencia)`; con Alemania cada 3 h se perdía ~1/3 de las celdas. Ahora el tope es `max(120, 1,5 × cadencia)` (Alemania: 270).
- **Hora 00 UTC:** `profile_day` hereda el estado final del día anterior (si existe) en lugar de dejar siempre vacía esa hora.
- **Cobertura:** se mide contra el día completo (antes empezaba en la primera ejecución del día y un corte de 18 h daba «100 %»); los días sin ejecuciones cuentan 0 de N en vez de omitirse. El primer día de cada fuente sigue empezando en su primera ejecución.
- **Documentación:** nueva sección «Definiciones de las medidas publicadas» en `DATA_DICTIONARY.md` (hora UTC, media simple sin ponderar, denominador, ventanas, rupturas, cobertura).
- Tests: `tests/test_science.py` (4).

## 2026-12-19 (Auditoría 4/6: robustez ante datos malformados y ruido de alertas)
- **Finlandia:** un registro malformado ya no aborta la captura (`KeyError` por `evseId`/`id`, geometría nula, potencia como cadena): se salta y se cuenta (`notes.registros_saltados`).
- **`current_type`:** ya no se inventa «AC»; solo si algún conector declara `power_type`/`powerType` AC (OCPI común, REVE, Finlandia). Sin dato → NULL.
- **Lituania:** un `refillPointStatus` sin `id` usa un índice posicional (`n0`, `n1`…) en vez de colapsar todos los slots de la estación en `#None`.
- **`build_site`:** cada fuente se construye aislada; si una falla (parquet corrupto o con otro tipo) se omite, se registra en `summary.build_errors` y **la web de los demás países se sigue publicando**. `jobs.check_stale` falla (anotación) y `jobs.alerts` abre/actualiza el issue por esa fuente (`web: …`), así que la omisión nunca es silenciosa. La concatenación de eventos tolera columnas/tipos distintos (`promote_options="permissive"`). Porcentajes sumados redondeados (`3.0100000000000002` → `3.01`).
- **Ruido de correo:** el paso `check_stale` de `site.yml` pasa a `continue-on-error` (anotación, ya no deja el job en rojo cada 30 min); el canal de alerta es el issue único de `jobs.alerts` (umbral `max(4 h, 4 ciclos)`).
- **No cambiado a propósito:** el respaldo `evse_id or uid` de OCPI (cambiarlo rompería la continuidad de series ya guardadas; los `uid` de Suiza son UUID). Riesgo teórico de colisión entre operadores solo si un feed mezcla CPO sin `evse_id`.
- Tests: `tests/test_robustez.py` (4) y uno en `tests/test_alerts.py`.

## 2026-12-19 (Auditoría 3/6: REVE)
- **Estado nulo ≠ retirado:** un EVSE que llega con `operational_status` nulo (o texto) ya NO se descarta: se guarda como UNKNOWN con `status_raw` conservado (`"null"`, o el valor recibido; `"TRUE"`/`"false"` en texto se aceptan). Antes quedaba fuera del estado y el CDC lo daba por desaparecido (tombstone tras 2 barridos). Mapeo `"null": UNKNOWN` documentado.
- **5xx y errores de red:** un 502/503/504 o un error de transporte/timeout se reintenta tras 10 s con un máximo de **2 reintentos por barrido** (`RETRY_5XX`); en 14 días hubo 7 fallos por 504 que perdían ~5 min de descarga. **El 429 sigue sin reintentarse** y no se cambia de clave (regla del proyecto).
- **403 = bloqueo:** se trata como el 429 (`RateLimited`: aborta y enfría hasta la hora siguiente, sin clave de reserva) en lugar de repetirse cada 30 min contra el bloqueo. Comentario de `reve.yml` corregido (`401/403` → solo `401` para la clave de reserva).
- Tests: 5 nuevos en `tests/test_reve.py`; ajustados 2 existentes (estado nulo y 403).

## 2026-12-19 (Auditoría 2/6: guarda de catálogos parciales y `flush` con reintentos)
- **Catálogos estáticos/tarifas:** `run_layer` guarda el recuento de la última captura (`state/<capa>_count_<fuente>.txt`) y **rechaza** (`PartialFeedError`) un catálogo nuevo con menos del 50 % de filas (mismo criterio que el CDC); `FORCE_KEYFRAME=1`/`FORCE_STATIC=1` lo permiten si el cambio es real. Antes solo se rechazaba el 0 %: un feed parcial sustituía al catálogo bueno y el mapa perdía estaciones. El recuento se siembra solo en la primera ejecución posterior.
- **`HFStorage.flush`:** `create_commit` se reintenta (hasta 5 intentos, backoff exponencial con jitter) ante 429/5xx y errores de red; un 4xx distinto de 429 no se reintenta. Antes un fallo transitorio perdía eventos, `ingestion_runs` y el estado de cuota/enfriamiento (p. ej. un 429 de REVE sin su cooldown). Además las altas se envían antes que los borrados y lo ya confirmado sale de `pending` (un reintento no repite lotes hechos).
- Tests: `tests/test_guards.py` (6).

## 2026-12-19 (Auditoría 1/6: Reino Unido, aislamiento de fallos por feed)
- **Problema (auditoría 2026-12-19):** en `uk_ocpi` un 403/429 de UN feed activaba el enfriamiento de TODA la fuente y abortaba el barrido de los demás (15 % de las ejecuciones en rojo en 12 días). Aislar sin más habría emitido tombstones falsos (los EVSE del feed caído desaparecen del barrido).
- **Cambio:** cada feed se descarga aislado. Un 403/429 pone SOLO a ese feed en enfriamiento (`state/cooldown_uk_ocpi_<feed>.json`, hasta la hora siguiente); `cooldown_on_429` de la fuente pasa a `False`. En dinámico, los EVSE de un feed caído **conservan su último estado conocido** (herencia desde el estado del día, o el de ayer) usando `state/uk_owner.json` (evse_id → feed, lo escribe cada barrido completo): sin tombstones falsos. Sin ese mapa no se hereda a ciegas (falla como antes). Si un feed falla y otros responden, la ejecución queda **OK** y el aviso se guarda en `ingestion_runs.error` (`run_layer` imprime `AVISO`); si fallan todos, falla con la causa original. En estático y tarifas **no se escribe un catálogo parcial** (se reintenta).
- **Infraestructura:** `Connector.storage` (lo inyecta `run_layer`) y `Fetched.notes["warning"]` (éxito parcial). Tests: 6 nuevos en `tests/test_uk.py` y ajuste de `test_audit.py`.
- **Riesgo conocido:** un feed caído de forma prolongada ya no pone nada en rojo (solo `ingestion_runs.error`); vigilarlo en `tools.health`.

## 2026-12-19 (Suiza: tarifas y marca temporal de origen)
- **Capa `tariffs` en `ch_ichtanke`** (`/ocpi/tariffs`, 3.560 tarifas en 4 páginas, 26 operadores; la ejecuta ya `daily.yml`). Mayoría en CHF (3.515); hay tarifas de CPO extranjeros en AED/EUR/GBP/AUD/SEK/USD que se conservan en su moneda. Los `id` de tarifa son únicos en la fuente hoy y se enlazan con el estático por `tariff_ids`. **Precios OCPI sin IVA** (cada componente lleva `vat`, 8,1 % en CH, dentro de `elements_json`); la fuente no lo declara aparte, por eso `tax_included` queda vacío: normalizar el IVA a partir de `elements_json` antes de comparar con otros países.
- **`src_ts_utc` por EVSE:** el `last_updated` de `/status` (instante del último cambio declarado por la fuente) se guarda como `src_ts_utc`, igual que en `es_reve`. No decide si hay evento (solo `status`/`status_raw`). Con ello se puede medir el retardo `ts_utc - src_ts_utc` y duraciones de avería/carga con la marca de la fuente.
- **Refactor:** paginación común `_paged()` para `/locations` y `/tariffs`. Tests: `tests/test_ch.py` (9). Captura real local: 3.560 tarifas (3.453 con precio de energía) y 10.082 EVSE con `src_ts_utc`.

## 2026-12-19 (Reino Unido: presupuesto horario por capa)
- **Problema:** `check_budget` contaba las ejecuciones por fuente, así que `dynamic` (2 barridos/h), `static` y `tariffs` de `uk_ocpi` competían por los mismos 4 huecos/h. El cron diario (04:50) coincidía con los barridos horarios y las **tarifas GBP se perdían** (`RateLimitExceeded: uk_ocpi: 4/4`, vistos el 18 y el 19/12; también algún barrido dinámico el 17/12 → ejecuciones en rojo y email).
- **Cambio:** nuevo atributo `Connector.budget_per_layer` (por defecto `False`) y parámetro opcional `layer` en `core/http.check_budget` (clave `state/ratelimit_<fuente>_<capa>.json`). Solo `uk_ocpi` lo activa; REVE y Corea conservan su contador global por fuente (`state/ratelimit_<fuente>.json`), porque su límite protege una cuota oficial. El enfriamiento ante 429 (`cooldown_on_429`) sigue siendo por fuente. Tests nuevos en `tests/test_uk.py` (2).
- **Sin cambios, a propósito:** REVE. En ~48 h, 8 de sus 10 fallos fueron 429 reales de la API (la regla del proyecto es no reintentar ni cambiar de clave), 2 fueron el limitador interno (3/3, retraso del cron de GitHub) y 1 un 504. Pendiente del propietario: la consulta escrita a Red Eléctrica (`docs/EMAILS.md`).

## 2026-12-19 (Suiza: migración del feed OICP a la API OCPI 2.3 del BFE; auditoría de salud)
- **Incidente:** desde el 2026-12-18 ~06:19 UTC `ch_ichtanke` devolvía `respuesta vacia` (el BFE vació los ficheros OICP de `data.geo.admin.ch` al migrar a «recharge my car»; el repo `SFOE/ichtankestrom_Documentation` documenta la API nueva). La guarda de `run.py` (`n == 0`) evitó escribir 19,7k tombstones falsos, pero la fuente quedó ~29 h sin captura y eso hizo fallar `dynamic-15min` (31 de 51 ejecuciones en ~48 h), `publish-site` (`check_stale`, 30 de 53) y `daily-static-and-compact`: de ahí los emails. La web siguió desplegándose (efecto de `artifact_uploaded` del commit 0A).
- **`connectors/ch_ichtanke/connector.py` reescrito** para `https://api.emobility-prod.prometheon.bfe.admin.ch/ocpi/` (OCPI 2.3, sin autenticación, límite 2000 peticiones/5 min por IP): catálogo desde `/locations` paginado (rechaza el barrido si faltan páginas según `X-Total-Count`) y estado en vivo desde `/status?date_from=` paginado por cursor (5000 por petición, solape de 1 h porque filtra por instante de recepción). **No se usa el estado embebido de `/locations`**: medido el 2026-12-19, su `last_updated` tiene mediana de ~32 días. Los registros de `/status` no traen `evse_id`; se cruzan con `/locations` por (país CPO, party, ubicación, uid). Guardas: respuesta OCPI con `status_code != 1000`, cobertura < 70 % del catálogo (medida ~85 %), cursor que no avanza y tope de páginas.
- **Ruptura de serie (documentar en el estudio):** hasta ~2026-12-18 06:09 UTC (última captura buena) la serie es OICP (~19,7k EVSE, solo `Occupied`); desde la migración es OCPI (~11,9k EVSE en el catálogo, ~10,1k con estado en vivo, **distingue `CHARGING`**). Los operadores sin estado en tiempo real (p. ej. EPO, AVI: ~1,8k EVSE) están en la capa estática pero no en la dinámica. Hueco de captura: de ~06:09 UTC del 18/12 hasta la primera captura nueva.
- **`mapping.yaml`** pasa a vocabulario OCPI (conserva los códigos OICP solo por trazabilidad). **Web:** Suiza pasa a `has_charging=True`; textos de metodología y tooltips actualizados en es/en/fr.
- **Tests:** nuevo `tests/test_ch.py` (8 tests: cruce `/status`↔`/locations`, cursor, duplicados, cobertura, paginación incompleta, error OCPI, cursor sin avance, estático y mapeo). Captura real local verificada (`LOCAL_ONLY=1`): dinámico 10.079 EVSE (2.º ciclo: 50 eventos), estático 11.880 (44 duplicados, 23 valores inválidos).
- **Operación tras el despliegue:** la primera captura del día compara con el estado final de ayer (feed antiguo): 10.079 / 19.672 = 0,51, justo por encima del guard de feed parcial (0,5). Como el cambio de fuente es real, se lanza una vez `gh workflow run dynamic.yml -f force_keyframe=true -f sources=ch_ichtanke`.

## 2026-12-16 (Shell Recharge UK activado y Ubitricity preparado)
- **`uk_ocpi`:** soporte de autenticación `auth: bearer` (`Authorization: Bearer <token>`), captura de `httpx.HTTPStatusError` 429 hacia `RateLimited` (cortando la cadena de excepción para saneación de secretos) y opciones por feed `pause_s` y `retry_429` (reintentos ante 429 respetando `Retry-After` o backoff creciente).
- **Shell Recharge activado (`shell`):** Eco-Movement PCPR API (`open-chargepoints.com/api/ocpi/cpo/2.2.1/locations/` y `/tariffs/`, `auth: bearer`, `UK_SHELL_TOKEN`). Verificado con captura real local (`LOCAL_ONLY=1`): 269 ubicaciones, 1.404 EVSE (1.231 DC / 173 AC hasta 400 kW) y 309 tarifas GBP (`party_id=TNM`). Total combinado `uk_ocpi`: 4.794 EVSE (0 inválidos, todos los estados mapeados) y 319 tarifas GBP.
- **Ubitricity preparado (`ubitricity`, `enabled: false`):** `UK_UBITRICITY_TOKEN` configurado en `.env` y secretos de GitHub; verificado HTTP 200 (12.630 ubicaciones = 127 páginas + 8 tarifas GBP, y soporte de `date_from` ~331 ubicaciones/30 min). Se mantiene pausado porque un barrido completo de 127 páginas supera los 13 min debido al límite por minuto de `open-chargepoints.com`; pendiente de decidir entre captura delta (`date_from`) o conector lento separado.
- **Web, workflow y tests:** atribución a Shell Recharge en es/en/fr (`site/index.html`, `site/metodologia.html`, `site/i18n.js`), `.env.example`, `.github/workflows/uk.yml` (`UK_SHELL_TOKEN`), `tests/conftest.py`, `tests/test_workflows.py` y nuevos tests unitarios en `tests/test_uk.py` (`auth: bearer`, wrapping de `httpx` 429 y `retry_429`).

## 2026-12-14 (GRIDSERVE UK activado)
- **`uk_ocpi`:** nueva autenticación `auth: header` (nombre en `header:`; GRIDSERVE usa `ec-subscription-key` = `UK_GRIDSERVE_TOKEN`) y feeds con `paginate: false` (una sola petición sin `offset`/`limit`; respuesta en lista JSON raíz o `{data}`). Protección anti-bucle: sin `X-Total-Count`, una página sin IDs nuevos corta el barrido.
- **GRIDSERVE activado** (verificado 2026-12-14 con la API real): 240 ubicaciones, 207 con `publish: true` (~2.400 EVSE, hasta 400 kW DC) + 7 tarifas GBP. Estados vistos: AVAILABLE, CHARGING, UNKNOWN y `OUT_OF_ORDER` (con guiones bajos), añadido a `mapping.yaml`.
- **Sonda, web y tests:** `probes/uk_probe.py` respeta `paginate` y listas raíz; atribución a GRIDSERVE (OGL v3.0) en es/en/fr (pie, cita y tabla de fuentes); comentario de `uk.yml`; tests nuevos en `tests/test_uk.py` (auth header, paginate false, anti-bucle, OUT_OF_ORDER).

## 2026-12-09 (Eco-Movement UK activado + catálogo NOBIL Noruega y Suecia)
- **Reino Unido (`uk_ocpi` + Eco-Movement):** soporte de autenticación `token_raw` (`Authorization: Token <clave>` sin Base64, verificado con HTTP 200 frente a 401 en Base64) y capa `tariffs` (`tariffs_url` en `feeds.yaml`). Activado `ecomovement` (IONITY UK: 91 ubicaciones, 942 EVSE con estado en vivo y `CHARGING`, más 3 tarifas ad-hoc en GBP bajo OGL v3.0); `char.gy` queda `enabled: false` en `feeds.yaml` por 403 a las IP de GitHub Actions. `max_requests_per_hour` pasa de 2 a 4 (2 dinámicas + 1 estática + 1 tarifas en la hora 04 UTC) y se reactiva el cron de `.github/workflows/uk.yml` (`25 * * * *` y `50 4 * * *`).
- **Noruega y Suecia (`no_nobil`, `se_nobil`):** nuevo conector `connectors/nobil/connector.py` (NOBIL API v3 `datadump.php`, CC BY 4.0) con sonda `probes/nobil_probe.py`. Filtra solo conectores eléctricos (`Energy carrier == Electricity`, descartando biogás e hidrógeno), agrupa conectores por `(International_id, EVSE UID)` (`#c<n>` si falta UID) dejando listo el enlace futuro con el stream WebSocket de Enova (`NOBIL Real-time`), añade cajas geográficas `NO`/`SE` en `core/clean.py` (atrapando 165 coordenadas erróneas en Suecia), sanea `NOBIL_API_KEY` en `core/redact.py` y `tests/conftest.py`, y se integra en `daily.yml`. Verificado con captura real local: 34.256 EVSE en Noruega (4.569 estaciones) y 66.883 en Suecia (8.617 estaciones válidas).
- **Web y pruebas:** `jobs/build_site.py` oculta `no_nobil`/`se_nobil` hasta su primera captura estática y los mantiene visibles mientras exista catálogo guardado; atribuciones, tabla `SRC_ROWS` y ciudades de RU/NO/SE añadidos en los 3 idiomas (`site/i18n.js`, `site/index.html`, `site/metodologia.html`, `site/app.js`). Nuevos tests en `tests/test_nobil.py` y ampliados en `tests/test_uk.py`, `tests/test_workflows.py` y `tests/test_site.py`.

## 2026-12-08 (Fase 0C: modo solo lectura en `HFStorage` y lectores puros)
- **`core/storage.py`:** `HFStorage(..., read_only=True)` omite `create_repo()` en el constructor (evitando 403 con tokens *fine-grained* de solo lectura) y bloquea `put`/`delete`/`flush` con `PermissionError`. `get_storage(read_only=True)` (o `HF_READ_ONLY=1`) prioriza `HF_TOKEN_READ` sobre `HF_TOKEN`.
- **Lectores puros actualizados:** `jobs/build_site.py`, `tools/health.py` y nueva bandera `jobs/check.py --read-only`. Aislamiento ampliado en `tests/conftest.py` y nuevos tests en `tests/test_storage_readonly.py`. Listo para que el propietario cree `HF_TOKEN_READ` y active el commit `0D` en `site.yml`.

## 2026-12-08 (Fase 0B: saneación de secretos en HTTP, logs, web e issues)
- **Prevención de fugas en origen (`core/http.py`):** ante 429/5xx, `http.get()` relanza un `httpx.HTTPStatusError` saneado sin query string (`clean_req`/`clean_resp`) y con `from None` (corta la cadena de excepción para que `traceback` nunca imprima `serviceKey` ni valores URL-encoded), preservando `.response.status_code` y `Retry-After` para `de_mobidata`, `set_cooldown` y `tests/test_audit.py`. `HttpStatusError` también elimina la query string.
- **Defensa en profundidad (`core/redact.py`):** enmascara parámetros sensibles de URL, prefijos conocidos (`hf_`, `ghp_`, `gho_`, `github_pat_`) y formas exactas/URL-encoded de las variables secretas registradas en `jobs/run.py`, `jobs/build_site.py` (`last_error`) y `jobs/alerts.py` (donde además neutraliza `@usuario`, backticks y `|`).
- **Tests (`tests/test_redact.py`):** fuga URL-encoded en 429, `set_cooldown` intacto, regresión `de_mobidata._page` con `Retry-After`, `retries=1` en `kr_ev`/`uk_ocpi` y `summary.json` saneado.

## 2026-12-08 (Fase 0A: arreglo de `publish-site` y verificación transitiva de SHA)
- **Arreglada la caída de `publish-site` por SHA pinning:** `actions/upload-pages-artifact` actualizado de `v3` (`56afc609…`, que invocaba `actions/upload-artifact@v4` sin SHA) a `v5.0.0` (`fc324d3547104276b827a68afc52ff2a11cc49c9`, con `include-hidden-files: true` para conservar `.nojekyll` y `upload-artifact` fijado internamente por SHA).
- **Resiliencia de `site.yml`:** `cancel-in-progress: false`; `deploy` pasa a depender del output `artifact_uploaded == 'true'` (omite despliegues rotos sin artefacto, pero **sigue publicando** cuando solo falla `check_stale`); nuevo modo `jobs.alerts --build-failed` sin dependencia de Hugging Face ni `summary.json`, restringiendo además la tolerancia al HTTP 422 únicamente a `POST /labels`.
- **Verificación en CI:** nuevo `tools/check_actions_sha.py` integrado en `ci.yml` para comprobar que las acciones compuestas tampoco llamen a sub-acciones sin SHA de 40 caracteres. Tests añadidos en `tests/test_workflows.py` y `tests/test_alerts.py`.

## 2026-12-07 (traspaso)
- **Preparado el traspaso a un equipo de agentes (Antigravity):** `docs/HANDOFF.md` (arquitectura, workflows, fuentes, web, decisiones, trampas, estado y pendientes con dueño), `docs/PROMPT_ANTIGRAVITY.md` (prompt de arranque con reglas y carriles de coordinación), `AGENTS.md` y `GUIDE.md` (secciones obsoletas) actualizados, y `tools/` con `health.py` (salud de la captura), `dev_site.py` (web local con datos reales) y `live_axe.py` (accesibilidad de la web publicada). Probadas las tres.

## 2026-12-07 (derechos)
- **Repositorio público sin licencia, todos los derechos reservados** (decisión de los autores: no compartir datos ni software por ahora; la licencia se decidirá con los resultados). Nota explícita en el README. Descartado pasar a privado: con cuenta gratuita pararía la captura (2.000 min/mes frente a ~1.000 al día) y la web (Pages no sirve repositorios privados); si algún día se quiere, migrar antes la captura a otra máquina para no perder datos. Datos en bruto siguen privados (Hugging Face).

## 2026-12-07 (autoría)
- **La cita del proyecto usa los nombres completos de los autores** (Mestrich Palau, P. y Sellart Garcia, M. T., 2026) en lugar del nombre de la cuenta de GitHub, en los tres idiomas de la metodología. Nuevo `CITATION.cff` (GitHub muestra «Cite this repository»). El nombre de usuario `POLiMAITE` solo permanece donde es una dirección (URL del repositorio y de la web).

## 2026-12-07 (revisión de funcionamiento y configuración de GitHub)
- **Configuración de GitHub endurecida con `gh`:** descripción, web y temas del repositorio; **secret scanning y push protection activados**, alertas de vulnerabilidades y actualizaciones de seguridad de Dependabot; **la rama `main` no admite force-push ni borrado** (sin exigir PR, no estorba el flujo de trabajo); **Actions exige fijar las acciones por SHA** (todas ya lo están).
- **Medición de capturas (24 h):** Países Bajos, Irlanda, Finlandia, Lituania y Suiza 78–80 de 96 (≈ 82 %, antes ≈ 33 %); Alemania 8/8; REVE 28/32 (2 barridos por ejecución horaria: 429 en 2 ocasiones, ver `GUIDE.md`); Reino Unido en pausa. axe en la web publicada: 0 violaciones (3 idiomas × escritorio y móvil × 5 pestañas + metodología).
- Pendiente de decisión: 5 PR de Dependabot abiertos (subidas mayores de acciones) y la licencia del repositorio.

## 2026-12-07 (Reino Unido en pausa)
- Con `gh` (recién instalado) se leyeron los logs: **char.gy responde 403 a los servidores de GitHub Actions desde la primera petición** (desde otras IP, 200), así que las ejecuciones de `uk.yml` fallaban cada hora. El workflow queda **pausado** (sin cron, solo manual) y listo para reactivar; el conector, los tests y la web (que oculta el Reino Unido sin datos) no cambian. Siguiente paso: que algún operador conceda acceso (plantilla en `docs/UK_OPERATORS.md`) o pedir a char.gy que permita las IP de GitHub.

## 2026-12-06 (REVE y Reino Unido: dos capturas por ejecución)
- El cron de GitHub llega a REVE y al Reino Unido ~1 vez por hora (ya lo vimos con `dynamic`). Para mantener los 2 barridos/h previstos, **cada ejecución programada hace dos barridos separados dentro del mismo job** (REVE: ~30 min entre inicios, pausa de 16 min tras un barrido de ~12; Reino Unido: pausa de 25 min) y el cron pasa a **horario** (`10 * * * *` y `25 * * * *`; el catálogo diario no cambia). Dos crons con jobs largos habrían encolado barridos de más y superado los 2/h. El test ejecuta el bash real del paso. Tests: 116.

## 2026-12-06 (enlaces compartibles)
- **La vista se guarda en la URL y se restaura al abrir el enlace:** idioma (`lang`), país (`c`), color del mapa (`color`), estados (`st`), indicador y fuentes de la gráfica (`ev`, `evs`), fuente del patrón semanal (`wk`), vista del mapa (`view=lat,lng,zoom`) y, en el `#`, la pestaña. Los valores de la URL se validan y los inválidos se ignoran; el enlace compartido manda sobre el idioma guardado. Botón **«Enlace»** en la barra superior que copia la URL de la vista (con confirmación «¡Copiado!»). Útil para citar una vista concreta en el artículo. Tests: 115 + 14 de navegador.

## 2026-12-06 (el mapa ya no rompe la web sin WebGL)
- **Fallo real encontrado por las pruebas de navegador:** en un navegador sin WebGL (algunos móviles antiguos, modo ahorro, entornos sin GPU) MapLibre lanzaba una excepción y `load()` se detenía: no se pintaban ni las tarjetas, ni las gráficas, ni las tablas. Ahora `initMap` captura el fallo, muestra un aviso (en los tres idiomas) y deja el resto de la web funcionando (tabla en «Datos», gráficas, calidad). Test de navegador con WebGL desactivado y test estático. Tests: 113 + 11 de navegador.

## 2026-12-06 (alertas y pruebas de navegador)
- **Alertas por issue de GitHub** (`jobs/alerts.py`, dentro de `site.yml`): un único issue con la etiqueta `alerta-datos` cuando una fuente en vivo lleva más de max(4 h, 4 ciclos) sin captura correcta; se actualiza el cuerpo, solo se comenta si cambia el conjunto de fuentes afectadas y se cierra solo al recuperarse. No bloquea la publicación (`continue-on-error`); el job de la web recibe `issues: write`. Complementa a `check_stale` (que falla el job y avisa por correo).
- **Pruebas de navegador real en CI** (`tests/e2e/`, Playwright + Chromium, trabajo `e2e` de `ci.yml`): carga sin errores, 5 pestañas con enlace directo y teclado, idiomas con persistencia, quesito interactivo, panel de filtros, gráfica con selector, tabla ordenable, sin desbordes en móvil y accesibilidad básica, con datos de ejemplo (`tests/e2e/fixtures/web_data`). Se omiten en local si no hay Playwright (`E2E_CHANNEL=chrome` usa el Chrome instalado). Tests: 111 + 10 de navegador.

## 2026-12-06 (Reino Unido: agregador propio)
- **Conector `uk_ocpi`**: agregador de feeds OCPI 2.2.1 de operadores (obligados por las Public Charge Point Regulations 2023 desde el 24-11-2024). Lista de feeds en `connectors/uk_ocpi/feeds.yaml` (anónimo, token OCPI en base64 o Basic, claves solo en variables de entorno), paginación `offset/limit` con `X-Total-Count`, deduplicación entre operadores, ubicaciones no publicadas descartadas, 99,5 % de completitud, **403 y 429 = cuota (enfriamiento)** y pausa de 2 s entre páginas (el WAF de char.gy bloqueó a esta IP con ~8 peticiones seguidas). Hoy activo: **char.gy** (abierto, ~6.200 ubicaciones). Workflow `uk.yml` (dinámico cada 30 min, catálogo diario) y la web muestra «Reino Unido (parcial)» solo cuando haya datos. 12 feeds más pendientes de solicitud al operador (plantilla y URLs en `docs/UK_OPERATORS.md`).
- `core.http.HttpResult` expone ahora las cabeceras (`headers`, en minúsculas). Tests: 108.

## 2026-12-06 (Corea del Sur preparada)
- **Corea del Sur (`kr_ev`) preparada y sin activar**: conector XML de K-eco / data.go.kr (instantánea con `stat` y hora de último cambio en KST→UTC, paginación de 9.999 filas, errores de la pasarela con HTTP 200, `confirm_missing`, 99,5 % de completitud, cuota agotada → enfriamiento), `probes/kr_probe.py`, workflow `kr.yml` solo manual, `docs/KOREA_SETUP.md`, caja geográfica de KR y fuente oculta en la web hasta su primera captura correcta. Faltan la clave `KR_API_KEY` (gratuita) y verificar con la sonda el significado real de `stat`. Reino Unido descartado por ahora (sin agregador nacional); resultados en `docs/COUNTRIES.md`. Tests: 98.

## 2026-12-06 (REVE: barrido más rápido, en prueba)
- **Pausa entre páginas de REVE: de 1,5 s a 0,7 s** (`REVE_PAUSE_S`). El barrido pasa de ~11 a ~5 min, de modo que el feed cambia menos mientras se pagina y hay menos huecos (el barrido nunca será exacto al 100 %: el API no ofrece una instantánea coherente). **En prueba:** REVE no declara límite global; si aparece algún 429 o 403 en `ingestion_runs` se vuelve a 1,5 s con una variable de entorno o cambiando la constante.

## 2026-12-06 (REVE: umbral de completitud)
- **El umbral de barrido completo de REVE baja del 99,9 % al 99,5 %** de `total-count`. Un barrido de las 13:45 UTC se rechazó con 44.692 de 44.756 EVSE (99,86 %) porque el feed cambia mientras se pagina (el barrido dura 5–17 min). Los EVSE que falten en un barrido no se dan por desaparecidos hasta faltar en dos seguidos (`confirm_missing`), y por debajo del 99,5 % se sigue rechazando. Metodología actualizada en los tres idiomas. Tests: +1.

## 2026-12-06 (centro del quesito)
- El porcentaje dentro del quesito se redibuja: anillo más fino (más espacio interior), número grande con el «%» en pequeño y gris, etiqueta de una o dos líneas centrada. Sin cambios de datos.

## 2026-12-06 (vuelven los quesitos, con cifras)
- **Resumen por fuente: vuelven las tarjetas con quesito interactivo, ahora con el desglose en cifras**: puntos totales y, para cada estado, número y % (Libres, En uso, Fuera de servicio, Desconocido); España (REVE) muestra operativos / fuera de servicio / desconocidos. El centro muestra «% en uso» y, al pasar el ratón o tocar una porción (o su fila), el valor de esa porción.
- **La tabla comparativa con números y % pasa a la pestaña Datos** (sustituye a la antigua, solo con %), con orden por columna, mini barra de distribución y fila de total; en móvil cada fila se apila. Tests: 90.

## 2026-12-06 (test intermitente en Windows)
- `LocalStorage.put` reintenta el renombrado del fichero temporal ante `PermissionError` (en Windows un antivirus o el indexador pueden retenerlo un instante). Solo afecta al almacenamiento local y a los tests; en producción se usa Hugging Face. Antes, `test_429_activa_enfriamiento…` fallaba aproximadamente 1 de cada 6 veces; ahora 0 de 15.

## 2026-12-06 (resumen en tabla)
- **El Resumen por fuente pasa de tarjetas con quesitos a una tabla** con lo que pidió el usuario: **puntos totales, libres, en uso (cargando u ocupados), fuera de servicio y desconocidos**, cada uno con su **número y su %**, más una mini barra de distribución y una fila de **total** (fuentes con ocupación en vivo). Antes solo se veían porcentajes. España (REVE) muestra «—» en libres y en uso (solo informa operativo / fuera de servicio; nunca se suma a libres) y una nota con su % operativo. En móvil cada fila se apila con sus etiquetas. Los quesitos se retiran (están en el historial de git).
- Los miles se agrupan siempre (4.147 en vez de 4147). Tests: 90.

## 2026-12-06 (quesitos interactivos)
- **Los quesitos reaccionan al ratón y al toque:** al pasar sobre una porción (o sobre su fila de la leyenda) el centro muestra el nombre y el porcentaje de esa porción, la porción se resalta y las demás se atenúan; al salir vuelve el valor principal. En pantallas táctiles el toque lo fija hasta tocar fuera. Sin paradas de tabulador extra (el desglose está en la leyenda y en la etiqueta accesible). Tests: 92.

## 2026-12-06 (quesitos)
- **Las tarjetas de fuente usan un gráfico de quesitos (anillo)** en lugar de la barra apilada: el porcentaje principal va en el centro («24,8 % cargando»), cada porción lleva su título y la leyenda mantiene formas y porcentajes. Etiqueta accesible con el desglose completo.
- **Decimales según el idioma** en tarjetas y leyendas (24,8 en español y francés, 24.8 en inglés; antes siempre con punto). Tests: 91.

## 2026-12-06 (título solo en Resumen)
- El titular, el subtítulo con el sello de frescura y la tira de cifras globales **ya no están fijos en todas las pestañas**: solo aparecen en Resumen. Mapa, Evolución, Calidad y Datos empiezan directamente por su contenido (el mapa sube ~190 px). El `h1` se mantiene oculto visualmente en todas las pestañas para lectores de pantalla.
- Corregida la insignia «Filtros 0», que se veía aunque no hubiera filtros activos. Tests: 90.

## 2026-12-06 (gráfica única)
- **Evolución: una sola gráfica grande** con selector de indicador (En uso = cargando u ocupados, Libres, Fuera de servicio) y de fuentes (botones que activan o desactivan cada línea; los no aplicables, como España en «Libres», aparecen atenuados). Sustituye a las tres gráficas pequeñas. Siete colores categóricos aptos para daltonismo y contraste ≥ 3:1 en claro y oscuro (`--c1`…`--c7`), más un trazo distinto por fuente (continuo, rayas, puntos) para que no dependa solo del color. Se adapta al ancho y se redibuja al mostrar la pestaña o redimensionar. El patrón semanal pasa a 3.2. Tests: 89.

## 2026-12-06 (mapa y tarjetas)
- **Tarjetas de fuente con barra apilada** (libres / cargando u ocupados / fuera de servicio / desconocido) y leyenda compacta con formas y porcentajes, en lugar de cuatro filas: la tarjeta mide ~275 px frente a ~365 px. La barra lleva el desglose en su etiqueta accesible.
- **Mapa a ancho completo y más alto** (74 % de la ventana). Los filtros pasan a un **panel flotante** sobre el mapa (botón «Filtros» con insignia del número de filtros activos, Esc cierra y devuelve el foco), junto al buscador y «Mi ubicación». Se elimina el subapartado 2.1 «Filtros» (queda 2.1 «Mapa interactivo»). axe 0 violaciones con el panel abierto. Tests: 88.

## 2026-12-06 (cabecera compacta)
- **Se elimina la cabecera enorme** (banda con titular de 38 px, subtítulo, cuatro tarjetas grandes y menús debajo, ~460 px). Ahora hay **una sola barra superior fija de ~55 px** con la marca, las 5 pestañas y los controles (Metodología, Código, idioma, tema). El titular pasa a un título normal de 26 px con el subtítulo y el sello de frescura en una línea, y las cifras globales a una **tira compacta** de 4 valores (las notas pasan a tooltip y lectores de pantalla; «techo teórico» queda en la propia etiqueta de la potencia).
- Metodología usa la misma barra. En móvil la marca se reduce al logo para que la barra ocupe dos filas (controles y pestañas). La página principal mide 1.170 px (escritorio) frente a los ~4.640 px del scroll largo. axe 0 violaciones en los tres idiomas. Tests: 87.

## 2026-12-06 (rediseño por pestañas)
- **La página principal pasa de un scroll largo (~4.640 px) a 5 pestañas** que muestran una sola cosa a la vez (1.100–1.600 px cada una): 1 Resumen, 2 Mapa, 3 Evolución (24 h y patrón semanal), 4 Calidad, 5 Datos (tabla y descargas). Patrón WAI-ARIA de pestañas: teclado (← → Inicio Fin), enlaces directos con `#mapa`, `#evolucion`, `#calidad`, `#datos` (los antiguos `#patron` y `#tablecard` redirigen), el mapa se redimensiona al mostrarse y el idioma conserva la pestaña. Numeración de apartados y subapartados actualizada.
- Móvil: las 5 pestañas caben sin desplazar. axe: 0 violaciones en las 5 pestañas. Tests: 86.

## 2026-12-06 (limpieza 2)
- **Tarjetas de fuentes:** sin la fila «Capturas 24 h» (está en Calidad de los datos).
- **Filtros del mapa:** el país sigue a la vista; «Color y estado» queda plegado con un resumen de lo activo («Color: estado · 4 de 4 estados»).
- **Solo catálogo (Francia):** una línea bajo las tarjetas en lugar de una tarjeta, y se quitan los subapartados 1.1 y 1.2. La página pasa de ~4.900 px a ~4.640 px (escritorio). Tests: 86.

## 2026-12-06 (limpieza de la página principal)
- **«Fuentes y licencias» sale de la página principal**: vive solo en la metodología (`metodologia.html#fuentes`). El pie queda en un párrafo con las atribuciones obligatorias (incluida Red Eléctrica de España y OpenStreetMap) y los enlaces a fuentes y licencias, metodología y código. Se eliminan las «Notas de lectura» del pie (su contenido ya está en la metodología).
- **Calidad de los datos compacta:** una fila por fuente con un cuadro por día (✓ ! ✕, no solo color) y la cobertura media, en lugar de 21 filas.
- Textos introductorios más cortos; nota del mapa reducida a lo esencial. La página pasa de ~6.150 px a ~4.900 px de alto en escritorio.
- Las traducciones sin uso se eliminan automáticamente (9 claves menos). Tests: 85.

## 2026-12-06 (selector de idioma)
- El selector de idioma pasa a ser un **menú desplegable propio con bandera** (SVG propios: los emoji de bandera no se ven en Windows), nombre del idioma, marca de selección y animación suave. Accesible: botón con `aria-haspopup`/`aria-expanded`, lista `listbox`, teclado (↑ ↓ Inicio Fin Intro Espacio Esc Tab), cierre al pulsar fuera y foco devuelto al botón. Probado en claro/oscuro, escritorio/móvil, axe 0 violaciones con el menú abierto.

## 2026-12-06 (francés)
- **Tercer idioma: francés** (`fr`), en la página principal y en la metodología. El botón ES/EN pasa a ser un **desplegable** (Español, English, Français). El idioma inicial sigue el del navegador (es, fr o, en otro caso, en).
- El buscador acepta los nombres de ciudad en los tres idiomas (p. ej. Genève, Geneva, Ginebra); la tabla de fuentes se ordena alfabéticamente también en francés.
- Tests: 83 (el francés debe tener exactamente las mismas claves que el inglés).

## 2026-12-06 (idiomas)
- **Web en español e inglés** (página principal y metodología). Selector ES/EN en la cabecera; el idioma se guarda en el navegador y, la primera vez, sigue el idioma del navegador. Cambia textos, nombres de fuentes, fechas, números, ejes y mensajes del mapa sin recargar y conservando filtros y vista.
- **Tabla de fuentes y licencias única** (`SRC_ROWS` en `site/i18n.js`), usada por el pie y la metodología, **ordenada alfabéticamente en cada idioma**.
- Corregida la nota del mapa (decía que España solo tenía catálogo; ahora tiene estado en vivo con REVE).
- Tests: 82 (claves de traducción completas, orden alfabético, versionado de `i18n.js`).

## 2026-12-06 (pie)
- Pie de página reorganizado en tres apartados (Notas de lectura, Fuentes y licencias, Más información). Las fuentes y licencias pasan a una tabla ordenada (mapa base, países, España y catálogo DGT) que incluye Finlandia, Lituania y Alemania, antes ausentes de la lista de fuentes.

## 2026-12-06 (autoauditoría)
- **Captura casi continua:** `dynamic.yml` hace 4 ciclos por ejecución (14 min entre ellos, ~48 min); con una ejecución en curso y otra en cola (cron `2,32`) la captura se acerca a 15 min aunque GitHub salte disparos.
- **Accesibilidad (axe-core 4.10, WCAG 2.1 AA, 8 combinaciones página × tema × viewport): 0 violaciones.** Corregidos: contraste de los números de apartado, enlace de atribución del mapa, regiones desplazables sin foco de teclado, favicon 404 en la metodología.
- **Buscador de ciudades** (83 ciudades de los países con datos, lista propia sin geocodificador externo).
- Medido con móvil 4G lento y CPU ×4: contenido en 5,9 s, mapa en 8,7 s, LCP 1,4 s, CLS 0,018.

## 2026-12-06 (mapa)
- **Puntos en el océano:** el catálogo de Francia incluía territorios de ultramar (Polinesia, Reunión, Guadalupe, Nueva Caledonia; 255 ubicaciones) y había 2 puntos con coordenadas erróneas en el golfo de Vizcaya y el Canal. `core/clean.BOXES` limita Francia a la metropolitana y Córcega y España a península, Baleares, Canarias, Ceuta y Melilla; `isolated_mask` descarta puntos a más de 100 km de cualquier otro (exentos: Laponia y Ceuta/Melilla).
- **Mapa:** los grupos muestran su número (icono dibujado en canvas, sin servidor de tipografías), la vista inicial es Europa pero se puede navegar por todo el mundo (sin límites de zoom ni de desplazamiento).

## 2026-12-06 (web v3)
- **Estructura:** la página se organiza en 6 apartados numerados con subapartados (1 Resumen, 2 Mapa, 3 Evolución, 4 Patrón semanal, 5 Calidad, 6 Datos y descargas) y un índice fijo arriba.
- **Fix móvil (verificado en Chrome real):** la página desbordaba en horizontal (872 px en un viewport de 390) por la rejilla de `main`; ahora `minmax(0,1fr)`.
- **Nuevo:** botón «Mi ubicación» (solo en el navegador), aviso al pasar sobre un grupo del mapa, gráfica de fuera de servicio (España y Países Bajos), tabla comparativa ordenable, descargas CSV de los agregados (resumen y series 24 h), «Solo catálogo» separado de «En vivo».
- Tests: 71 (ids de `app.js` presentes en el HTML, índice de apartados, rejilla sin desborde).

## 2026-12-06 (REVE x2)
- REVE: **2 barridos por hora** (crons :10 y :40; 2/5 del límite oficial). Catálogo diario movido a las 04:20. `check_budget` (3/h) y el enfriamiento ante 429 sin cambios.

## 2026-12-06
- **REVE cada hora** (antes cada 6 h): REVE no declara límite global y el oficial es de 5 por consulta y hora; un barrido por hora usa 1/5. `check_budget` sigue limitando a 3/h y el 429 sigue enfriando hasta la hora siguiente. Tombstones de España con ≈1 h de retraso.

## 2026-12-05 (tercera ronda de auditoría)
- **Tombstones confirmados** (`confirm_missing`, REVE y Alemania): un EVSE solo se da por desaparecido si falta en dos barridos seguidos (`state/missing_<fuente>.json`).
- **`FORCE_KEYFRAME=1`** también fuerza el keyframe ante caídas intradía; inputs `force_keyframe` (dynamic, reve, dynamic-slow) y `sources` (dynamic) en `workflow_dispatch`.
- **Perfil horario:** campo `age_min`; el patrón semanal descarta celdas con más de 120 min desde la última captura correcta.
- **Compactación:** un solo listado por fuente y ventana de 7 días.
- **Web:** `?v=<hash>` en `app.js`/`style.css`; la forma (círculo, cuadrado, rombo, anillo) distingue el estado además del color; el tooltip de las gráficas se anuncia (`aria-live`) y el foco se conserva al refrescar.
- Cuarta auditoría (8,2): `FORCE_KEYFRAME` omite la confirmación (evita fuente atascada); `sources` de dynamic.yml rechaza `es_reve`/`de_mobidata`; recursos con hash en el nombre (`app.<hash>.js`); consultas de `samples/README.md` corregidas y probadas con DuckDB; `age_min`, 120 min y `missing_*.json` documentados.
- Tests: 68.

## 2026-12-04 (ampliación)
- **Alemania** (`de_mobidata`, MobiData BW): conector parcial con paginación, pausas y reintentos ante 429; workflows `dynamic-slow` (3 h) y `static-slow` (semanal). Conectores marcados `slow` quedan fuera de los ciclos por defecto.
- **Rendimiento:** los eventos del día se fusionan en un solo fichero al llegar a 8 (acota las lecturas por ciclo; antes crecían sin límite).
- **Contexto:** `jobs/context.py` (precio mayorista y clima) y `jobs/profiles.py` (perfil horario diario) dentro de `daily.yml`.
- **Web:** patrón semanal (mapa de calor) y panel de calidad de datos (capturas correctas/esperadas por día).
- **CI:** `keepalive.yml`; `docs/EXTERNAL_TRIGGER.md` (el cron de GitHub se salta la mayoría de ejecuciones).

## 2026-12-04 (coordenadas)
- Fix: puntos con coordenadas absurdas en la fuente (p. ej. NL en EE. UU., (0,0)) se anulan en la limpieza (`core/clean.coord_ok`, cajas por país) y se filtran también en el mapa con datos antiguos.

## 2026-12-04 (web v2)
- Cabecera con cifras globales (cargando ahora, libres, potencia nominal como techo teórico, fuentes al día), botón de tema claro/oscuro con mapa atenuado, color del mapa por estado o por potencia, esqueletos de carga y ajustes para móvil.

## 2026-12-04 (auditoría)
- **Auditoría integral** (`docs/AUDIT_2026-12-04.md`): 25 hallazgos corregidos, el resto priorizado.
- Núcleo: tombstones de EVSE desaparecidos, diff por `(status, status_raw)`, feed parcial rechazado, `LOCAL_ONLY`, reintentos en descargas de HF, `HttpStatusError`, `ts` tras la descarga, `utc_today()`, hash independiente del orden, `core/clean.py` (dedup, potencias, coordenadas), potencia OCPI con respaldo V×A, compactación de `ingestion_runs` sin pérdida.
- Conectores nuevos: **Finlandia** (`fi_digitraffic`) y **Lituania** (`lt_vialietuva`).
- Web: regla de color explícita, errores visibles con reintento, recarga cada 10 min, SRI, atribución con enlaces, generación en paralelo y por día.
- CI: permisos mínimos, acciones fijadas a SHA, Dependabot, `check_stale`, `daily` con pasos independientes; dependencias fijadas; `.gitignore` ampliado; sonda REVE bloqueada sin autorización.
- Incidente: una prueba con `DATA_DIR` escribió capturas de FI/LT en el dataset real (datos legítimos; sin pérdida). Causa: `.env` tenía prioridad. Corregido con `LOCAL_ONLY`.

## 2026-12-04
- **Web:** `jobs/build_site.py` + `site/index.html` (mapa MapLibre con estaciones agrupadas y filtros, KPIs por fuente con hora
  de última captura, gráficas 24 h, tabla) y workflow `site.yml` (publica en GitHub Pages cada 30 min). Probado en local con datos reales.
- **Guía viva:** `AGENTS.md`, `GUIDE.md`, este changelog.
- **Fix CI:** `get_storage()` falla con error claro en GitHub Actions si faltan `HF_REPO`/`HF_TOKEN` (antes escribía en
  disco efímero y terminaba en verde). Test añadido.
- **Nube operativa:** secretos de GitHub corregidos (dos secretos, no uno); `dynamic-15min` y `daily-static-and-compact` en verde.
- **Almacén:** backend `HFStorage` (dataset privado de Hugging Face, commits agrupados). Estado previo reconstruido de keyframe +
  eventos (se eliminó `state/last.parquet`). Compactación diaria también para `ingestion_runs`.
- **Decisiones:** Google Drive y Cloudflare R2 descartados (ver `GUIDE.md` §5).
- **Fuentes:** conectores NL (NDW), IE (TII), CH, ES (NAP), FR (IRVE). Nuevo estado `CHARGING`. Tarifas OCPI (NL, IE).
- **Investigación:** sondeo de 22 países (`docs/COUNTRIES.md`); contactos y plantillas para pedir histórico (`docs/EMAILS.md`).
- Repo publicado en `github.com/POLiMAITE/EVChargers` (público); `.env`, `data/`, `probes/out/`, `site_out/` ignorados.

## 2026-12-04 (noche)
- Verificada la captura de Alemania en local: 135.104 registros, sin 429, 637 s. Anotado el backlog «proyecto futuro fuera de Europa» (Corea del Sur, NREL, Open Charge Map).
- Web: nueva página metodologia.html (copiada por build_site) y enlace en el pie. Nuevo jobs/backup.py (snapshot_download incremental a ./backup, ignorado por git; sin probar con el dataset real). .gitignore: backup/ y data_test/.
- Web: rediseño visual. Hoja compartida site/style.css (copiada por build_site) con tokens claro/oscuro, banda de cabecera con navegación, tipografías Sora + Figtree, tarjetas y pie coherentes; metodologia.html usa el mismo estilo. El JS y los nombres de variables CSS (--s1, --good, --busy...) no cambian.
- Fix: la captura estatica de Suiza fallaba (ArrowTypeError: numero donde el esquema espera texto) y tumbaba daily-static-and-compact del 2026-12-05. core/schemas.to_parquet_bytes convierte a texto las columnas string. Test nuevo.
- Nuevo conector es_reve (Mapa REVE, API externa v1): dinámico (operational_status, booleano) y estático (/locations). Estado nuevo OPERATIONAL=6. Workflow reve.yml (6 h + catálogo diario, concurrency datalogger-slow). Web: tarjeta «% operativos», excluida de «libres/monitorizados»; catálogo REVE sustituye al NAP en el mapa. Tests: tests/test_reve.py.
- es_reve: failover entre claves REVE_API_KEY, _2, _3 solo ante 401/403 (repite la misma página con la siguiente); un 429 aborta sin cambiar de clave. Tests.
- **Fiabilidad:** `dynamic.yml` pasa a `2,32 * * * *` con 2 capturas por ejecución (medido: el cron `*/15` ejecutaba ~25 %); `ci.yml` ejecuta los tests en cada push; `dynamic-slow.yml` captura el catálogo de Alemania si falta (`jobs.run static --if-missing`).
- **REVE:** `src_ts_utc` (instante declarado por la fuente) en `events`; validación contra `total-count` (rechaza barridos <99 %); patrón semanal de España = % fuera de servicio; popup propio.
- **Web:** refresco sin recargar la página (`softRefresh`), atribución explícita de Red Eléctrica de España, favicon y meta descripción.
- **Tests:** `tests/conftest.py` aísla credenciales y bloquea conexiones de red reales (un test llegó a llamar a la API de REVE). 36 tests.
- **Auditoria independiente 2026-12-05 (6,2/10) y correcciones:** `reve.yml` ya no hace un 5.o barrido al dia ni comparte concurrencia con Alemania; `daily.yml` en su propio grupo (GitHub solo conserva UNA ejecucion pendiente por grupo y cancelaba capturas); enfriamiento persistente tras un 429 (`state/cooldown_<fuente>.json`) y tope de 3 ejecuciones/hora para REVE; failover de claves solo ante 401 (un 403 puede ser un bloqueo); `total-count` y `total-pages` obligatorios, umbral 99,9 % tambien en el catalogo; keyframe validado contra el estado final de ayer; Alemania sin doble reintento ante 429 y respetando `Retry-After`; compactacion de los ultimos 7 dias; perfil horario sin celdas «heredadas»; permisos de Pages solo en el job de despliegue; `dynamic.yml` con timeout de 40 min.
- **Web:** colores de estado revalidados para daltonismo (verde/rojo ΔE 4 -> 20 en claro, 13 en oscuro), fuentes autoalojadas (sin Google Fonts), CSP, tabla del patron semanal accesible, la seleccion del patron semanal sobrevive al refresco, el tema actualiza los colores del mapa, «N paises» cuenta paises. Metodologia: sesgos, `OPERATIONAL`, sello temporal de los barridos.
- **Segunda auditoria (7,2/10) y correcciones:** Alemania vuelve a reintentar 5xx y errores de red (3 veces) con un solo nivel de reintento ante 429; `FORCE_KEYFRAME=1` (y entrada `force_keyframe` en `dynamic.yml`) para aceptar un recuento que baja de verdad; `cdc._load_rows` tolera un fichero borrado por la compactacion durante el listado; el enfriamiento ante 429 solo se consulta en conectores con `cooldown_on_429` (REVE), sin lecturas extra a Hugging Face; `site.yml` da `pages: write` tambien a `build` (configure-pages); `daily.yml` con timeout de 60 min.
- **Web:** JavaScript en `site/app.js` y CSP sin `unsafe-inline` en scripts; graficas navegables con teclado; colores de estado con contraste >= 3:1 en claro y oscuro y separacion deuteranope validada (claro verde #1f9d55 / rojo #b3262e; oscuro #2fb064 / #d4474f); aviso de unidades (Lituania ranuras, Alemania parcial) en el resumen; `tests/test_site.py`.
