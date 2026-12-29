# Diario de eventos que afectan a los datos (rupturas, huecos y cambios de método)

Para el estudio y los revisores: **qué cambió en la captura y cuándo**, de modo que ninguna serie se interprete sin su contexto. Cada fila indica su origen:
`[CHANGELOG]` = entrada fechada de `docs/CHANGELOG.md`; `[medido]` = comprobado con datos reales o logs de GitHub Actions; `[sin determinar]` = se observa pero no se
ha investigado la causa. **Se mantiene al día en cada cambio que afecte a datos** (regla de `AGENTS.md`). Última revisión: 2026-12-29.

Cómo usarlo: la fuente de verdad de la **cobertura** es `meta/ingestion_runs/` (una fila por ejecución y capa: `ok`, `records`, `error`). Un «no evento» en `dynamic/` solo
significa «sin cambios» si `ingestion_runs` muestra una captura correcta en esa ventana. El panel de calidad de la web (`summary.quality`) resume las últimas 7 jornadas.

## 1. Cronología

| Fecha (UTC) | Fuente | Evento | Efecto en los datos | Origen |
|---|---|---|---|---|
| 2026-12-04 | todas | Inicio de la captura: NL, IE, CH (OICP), ES (DGT) y FR en catálogo; Finlandia y Lituania se añaden ese mismo día; Alemania parcial (MobiData BW) | Nada anterior a esta fecha. Una prueba con `DATA_DIR` escribió capturas de FI/LT en el dataset real (datos legítimos, sin pérdida) | [CHANGELOG] |
| 2026-12-05 | todas | Nueva columna `src_ts_utc` en eventos | Nula en todo lo anterior y en casi todas las fuentes (solo REVE, y Suiza desde 2026-12-19) | [CHANGELOG] |
| 2026-12-05 | REVE, DE | Tombstones confirmados (`confirm_missing`): un EVSE se da por desaparecido solo si falta en **dos** barridos seguidos | Las desapariciones de ES/DE se registran con ~1 barrido de retraso | [CHANGELOG] |
| 2026-12-05/06 | NL, IE, FI, LT, CH | El cron de GitHub ejecutaba solo ~25–33 % de las capturas previstas; `dynamic.yml` pasa a 4 ciclos por ejecución (cada ~14 min) | Cobertura < 100 % hasta que se estabilizó (ver 2026-12-13…15) | [CHANGELOG] |
| 2026-12-06 | ES (REVE) | Cadencia: cada 6 h → cada hora → 2 barridos/h (crons :10/:40, luego 2 barridos por ejecución); pausa entre páginas 1,5 → 0,7 s (barrido de ~11 a ~5 min); umbral de completitud 99,9 → 99,5 % | La resolución temporal de REVE **no es homogénea** antes y después del 2026-12-06 | [CHANGELOG] |
| 2026-12-07 | UK | `uk.yml` pausado: char.gy responde 403 a las IP de GitHub Actions | Sin datos de UK del 2026-12-07 al 2026-12-09 | [CHANGELOG] |
| 2026-12-07 10:47 → 2026-12-08 | web | `publish-site` caído (acción de artefactos de Pages) | **Solo la web**; la captura no se interrumpió | [CHANGELOG] |
| 2026-12-09 | UK | Reactivado con Eco-Movement (IONITY UK, ~942 EVSE) | **Composición de UK variable en el tiempo** (ver filas siguientes): no comparar recuentos totales entre fechas | [CHANGELOG] |
| 2026-12-09 | NO, SE | Catálogo NOBIL (solo estático, sin estado en vivo) | Sin series temporales de uso | [CHANGELOG] |
| 2026-12-13…15 | NL, IE, FI, LT, CH | Cobertura diaria del 54–63 % de las capturas esperadas (61/96, 51/94, 54/96) | Huecos de ~40 % del día. A partir del 2026-12-16 ≈ 100 % (98–100 de 96) | [medido]; causa del cambio [sin determinar] |
| 2026-12-14 | UK | Se añade GRIDSERVE (~2.400 EVSE con CHARGING) | UK sube de ~942 a ~3.400 EVSE | [CHANGELOG] |
| 2026-12-16 | UK | Se añade Shell Recharge (1.404 EVSE) | UK ≈ 4.800 EVSE. Ubitricity preparado, desactivado | [CHANGELOG] |
| 2026-12-18 ~06:09 | CH | Última captura correcta del feed OICP | Hueco de ~29 h | [medido] |
| 2026-12-18 06:19 | CH | El BFE vacía el feed OICP y migra a la API OCPI 2.3 | **Ruptura de serie**: antes ~19,7k EVSE y solo «ocupado»; después ~11,9k en catálogo (~10,1k con estado en vivo) y **sí distingue CHARGING** | [medido] |
| 2026-12-19 11:58 | CH | Primera captura OCPI (keyframe forzado) | Fin del hueco. Perfil semanal de «cargando» de CH solo desde esta fecha (`CHARGING_SINCE`) | [CHANGELOG] |
| 2026-12-19 | UK | `check_budget` por (fuente, capa) | Antes, las tarifas diarias de UK se perdían cuando coincidían con los barridos (vistas el 18 y 19/12; anteriores [sin determinar]) | [medido] |
| 2026-12-19 | UK | Aislamiento por feed | Antes, el fallo de un feed (403/429) abortaba el barrido de todos: 27 de 182 ejecuciones de UK (≈15 %) fallaron en 12,8 días, parte de ellas por este motivo (reparto por feed no medido). Ahora los EVSE de un feed caído conservan su último estado | [medido] |
| 2026-12-19 | ES (REVE) | Un EVSE con estado nulo ya no se descarta: se guarda como UNKNOWN (`status_raw="null"`) | Antes quedaba fuera del estado y generaba un tombstone tras 2 barridos | [CHANGELOG] |
| 2026-12-19 | todas | Guarda de catálogos parciales (< 50 % del recuento anterior se rechaza) y reintentos en `flush` | Antes un catálogo truncado podía sustituir al bueno | [CHANGELOG] |
| 2026-12-21…22 | CH | El BFE conecta más operadores: catálogo 11,9k → 18,5k EVSE (ubicaciones 4,6k → 10,2k); con estado en vivo ~10k → ~15k | **Salto en `evse_total` por operadores nuevos, no por infraestructura nueva.** Además, 7 de 28 ejecuciones de `dynamic-15min` fallaron en `ch_ichtanke` (75/92 capturas OK en 24 h) hasta el arreglo del 2026-12-22 | [medido] |
| 2026-12-21 | DE | Nuevo catálogo completo del registro de la Bundesnetzagentur (`de_bnetza`, solo estático, ~214k puntos) | Primera captura en la siguiente ejecución de `static-slow`; solo cubre instalaciones notificadas y se solapa con `de_mobidata` | [CHANGELOG] |
| 2026-12-19 | web | Patrón semanal en **hora local** del país (antes UTC); hora 00 heredada; antigüedad máxima según cadencia (DE: 270 min); cobertura medida contra el día completo | Los patrones semanales publicados antes de esta fecha no son comparables en hora/cobertura | [CHANGELOG] |
| 2026-12-29 (al desplegar) | DE | Barrido completo solo de madrugada; el resto de capturas piden los puntos modificados desde la anterior y heredan el resto | Menos huecos de día. Un punto retirado desaparece hasta 24 h después (48 h como máximo). La fecha exacta es la primera ejecución correcta de `dynamic-slow` con este cambio | [medido] en local |

## 2. Limitaciones permanentes (no son incidentes)

- **España (REVE):** solo `OPERATIONAL`/`OUT_OF_ORDER` (booleano); nunca disponible/cargando/ocupado. Unos 4 de los 48 barridos diarios fallan por 429 reales de la API (no se reintentan, por regla del proyecto; 8 en 48 h medidos el 2026-12-21): cobertura típica ~38–45 de 48.
- **Lituania:** la unidad es la «ranura» de estado, no el conector (en ~45 % de las estaciones no coincide con el catálogo). ~29 % de las ranuras figuran averiadas en el feed (1.090 de 3.760 estaciones con todas sus ranuras averiadas, medido el 2026-12-19): comprobar antes de interpretarlo como fiabilidad real.
- **Alemania:** subconjunto con tiempo real (14 fuentes de MobiData BW), captura cada 3 h. **Huecos no aleatorios hasta el arreglo de M2:** del 2026-12-22 al 2026-12-29 fallaron 8 de las 23 ejecuciones iniciadas entre las 9 y las 17 h UTC y ninguna de las 37 restantes, así que esas horas están infrarrepresentadas en el perfil horario.
- **Suiza (OCPI):** ~1,8k EVSE de operadores sin estado en tiempo real (p. ej. EPO, AVI) están en el catálogo pero no en la capa dinámica. Precios sin IVA (OCPI).
- **Reino Unido:** parcial (Eco-Movement, GRIDSERVE y Shell); char.gy desactivado (403) y Ubitricity pausado.
- **España (DGT), Noruega, Suecia:** solo catálogo, sin estado.
- **Austria (`at_econtrol`) y Polonia (`pl_eipa`):** las series empiezan el 22/12/2026. **Ubitricity (`uk_ubitricity`):** sin serie todavía (feed vacío el 22/12/2026); cuando arranque, un punto retirado desaparecerá en el barrido completo siguiente (hasta 24 h después). En Polonia, un estado antiguo se conserva tal como lo declara la fuente.
- **Portugal (`pt_mobie`) y Dinamarca (`dk_spirii`):** las series empiezan el 22/12/2026. `dk_spirii` es un solo proveedor: no usar como cifra nacional; su lista de operadores está fijada en el conector y un operador nuevo no entraría.
- **Luxemburgo (`lu_chargy`):** la serie empieza el 22/12/2026. Solo la red Chargy (no es todo el país).
- **Francia (`fr_irve`):** hasta el 22/12/2026 solo catálogo (base antigua de data.gouv.fr). Desde entonces, catálogo consolidado de transport.data.gouv.fr (ruptura de serie en el catálogo) y estado en vivo para parte de los puntos; `status` pasa a `UNKNOWN` si el dato declarado tiene más de 7 días. No distingue «cargando».
- **Marca temporal:** `ts_utc` es el instante de la captura (tras la descarga), no del cambio; el error está acotado por ±½ cadencia. `src_ts_utc`, cuando existe, es el instante declarado por la fuente.

## 3. Antes de congelar la versión para el estudio (Freeze)
- Revisar esta tabla y completar los `[sin determinar]` (en especial la cobertura del 2026-12-13…15 y las tarifas de UK anteriores al 2026-12-18).
- Fijar la ventana `[T_inicio, T_fin]`, el SHA de `git`, el manifiesto SHA-256 de la copia (`jobs/backup.py`) y las versiones de dependencias (`requirements.txt`).
- Enumerar los días con cobertura < 98 % por fuente a partir de `ingestion_runs` y decidir su tratamiento (exclusión o censura) **antes** del análisis, y registrarlo en el plan de análisis (SAP).
