# Diccionario de datos

Todas las marcas de tiempo en **UTC**. Potencia en **kW**, precios en la moneda indicada (EUR/kWh salvo que se diga otra cosa).
Los ficheros viven bajo la raíz del bucket (o `DATA_DIR`).

## Estados normalizados (`status`, int8)
| Código | Nombre | Significado |
|---|---|---|
| 0 | UNKNOWN | Desconocido, no mapeado, retirado o planificado |
| 1 | AVAILABLE | Libre |
| 2 | OCCUPIED | Ocupado/bloqueado sin que la fuente confirme carga |
| 3 | OUT_OF_ORDER | Fuera de servicio |
| 4 | RESERVED | Reservado |
| 5 | CHARGING | Cargando (solo fuentes OCPI/DATEX: NL, IE, FI, LT, DE, GB) |
| 6 | OPERATIONAL | Operativo, SIN detalle de libre/ocupado/cargando (`es_reve`: la ruta masiva de REVE da un booleano; `fr_irve`: en servicio con ocupación «inconnu»). No equivale a AVAILABLE |

**Austria (`at_econtrol`):** `evse_id` = id del `refillPoint` DATEX II; `status_raw` = estado DATEX (`blocked` = `OCCUPIED`; `inoperative`/`outOfOrder` = `OUT_OF_ORDER`; `planned`/`removed` = `UNKNOWN`).

**Polonia (`pl_eipa`):** `evse_id` = `PL-EIPA-<id del punto>`; `status_raw` = `availability|status` (1|1 libre, 1|0 ocupado, 0|x fuera de servicio; vacío = sin estado). El instante de la fuente puede tener meses.

**Portugal (`pt_mobie`):** `evse_id` = `<id de estación>/<id del punto>` (el id del punto solo no es único); `status_raw` = estado DATEX II, con la misma correspondencia que Austria; sin instante de la fuente por punto.

**Dinamarca (`dk_spirii`):** solo Spirii; `evse_id` = `idG` del punto (p. ej. `cp-DK.SPI.…`); `status_raw` = estado DATEX II; `src_ts_utc` = `lastUpdated`. El feed puede incluir ubicaciones fuera de Dinamarca: sus coordenadas quedan vacías. Muchos puntos declaran potencia 0: `max_power_kw` queda vacío.

**Luxemburgo (`lu_chargy`):** solo la red Chargy; cada conector es un EVSE (`LU-CHARGY-<id>`), `status_raw` = estado OCPP publicado; `OFFLINE` = `UNKNOWN`.

**Francia (`fr_irve`):** `status_raw` = `etat_pdc|occupation_pdc`. Si el `horodatage` declarado tiene más de 7 días (o no se puede leer), `status` = `UNKNOWN` aunque `status_raw` diga `libre`. Si hay varias filas por punto, vale la más reciente. `src_ts_utc` = `horodatage` solo cuando trae huso horario.

`status_raw` conserva SIEMPRE el código original; **un cambio de `status_raw` con el mismo `status` también genera evento**.
Tombstone: cuando un EVSE desaparece del feed se escribe un evento con `status=0` y `status_raw="__MISSING__"` (el estado reconstruido lo elimina). El mapeo por fuente está en `connectors/<fuente>/mapping.yaml`.
**Operador sin respuesta (`uk_ocpi`, desde 2026-12-29):** `status=0` y `status_raw="__STALE__"` = el operador lleva más de 3 h sin responder y el estado del punto no se conoce. Durante las primeras 3 h se conserva el último estado conocido (`ingestion_runs.error` lo indica). No es un código de la fuente.
**⚠️ Excluir Shell Recharge del 2026-12-23 08:01 UTC al 2026-12-29 16:10 UTC:** el estado de sus 1.416 EVSE quedó congelado hasta las 15:36 UTC del 29/12 (no hubo respuesta del operador) y figura como `__STALE__` desde entonces hasta las 16:10, primera captura real. Se identifican por `operator = 'Shell Recharge'` en `static/source=uk_ocpi`. Los perfiles diarios de `uk_ocpi` de esos días y el patrón semanal también los incluyen.
**Suiza:** hasta ~2026-12-18 06:09 UTC (feed OICP) no distinguía "cargando" de "ocupado" (ambos llegaban como `Occupied`); desde la migración a la API OCPI 2.3 del BFE sí distingue `CHARGING` (`status_raw` OCPI: `AVAILABLE`, `CHARGING`, `BLOCKED`→OCCUPIED, `INOPERATIVE`/`OUTOFORDER`→OUT_OF_ORDER...). **Ruptura de serie:** no mezclar `CHARGING` de CH anterior y posterior a esa fecha. Un código nuevo no mapeado pasa a UNKNOWN (nunca se inventa).

## `dynamic/source=S/country=C/year=Y/month=M/day=D/`
- `keyframe.parquet`: estado completo en la primera captura del día UTC.
- `events_HHMMSS.parquet` -> compactado a `events.parquet` al día siguiente: solo EVSE cuyo estado **cambió**.
- Columnas: `evse_id, ts_utc, status, status_raw, run_id, src_ts_utc`. `src_ts_utc` (opcional, nulo en ficheros anteriores a 2026-12-05 y en casi todas las fuentes) es el instante del último cambio **declarado por la fuente** (`es_reve`: `last_operational_status_updated`; `ch_ichtanke`, desde 2026-12-19: `last_updated` de `/status`); no decide si hay evento.
- Reconstruir el estado en un instante T: último evento <= T por `evse_id` (`ASOF JOIN`/`arg_max`), con el keyframe como base.
- **Un hueco de eventos solo significa "sin cambios" si `ingestion_runs` muestra una ejecución correcta en esa ventana.**

## `static/source=S/capture_date=D/static.parquet`
Se escribe solo cuando el contenido cambia (hash en `state/`). En `uk_ocpi` (catálogo y tarifas), la columna `capture_date` puede ser anterior a la de la carpeta: son filas de un operador que ese día no respondió. `first_seen`/`last_seen` se derivan comparando capturas.
Columnas: `source, country, station_id, evse_id, lat, lon, operator, address, postcode, municipality, region,
max_power_kw, current_type (AC|DC), connector_types, access_24h, tariff_ids, capture_date`.
**Limpieza aplicada antes de guardar** (se cuenta en `ingestion_runs.n_dups/n_invalid`): `evse_id` duplicado → se conserva la primera fila; `max_power_kw` fuera de (0, 1500] → NULL (probable error de unidades; no se adivina); lat/lon fuera de rango → NULL.
`max_power_kw` en OCPI: `max_electric_power`/1000; si falta, voltaje × amperaje (×3 en AC trifásico). `current_type`: Francia lo deriva del tipo de conector (CCS/CHAdeMO → DC); Lituania lo deja NULL.
Lituania: el «EVSE» es una *ranura de estado* (`<estación>#<id>`); posición, operador y potencia son de la estación.
Noruega y Suecia (`no_nobil`, `se_nobil`, NOBIL API v3): solo conectores eléctricos (`Energy carrier == Electricity`; se descartan biogás e hidrógeno). Los conectores que comparten `EVSE UID` dentro de una estación se agrupan en un único EVSE (`<International_id>#<evseUId>`); los heredados sin UID usan `<International_id>#c<índice>`.

## `tariffs/source=S/capture_date=D/tariffs.parquet` (OCPI: NL, IE, GB; Finlandia vía Digitraffic)
`source, tariff_id, party_id, currency, price_energy_kwh, price_time_h, price_flat, has_time_windows, tax_included, elements_json`.
`tax_included` (texto de la fuente, p. ej. `NO` en Finlandia): **los precios de Finlandia no incluyen IVA**; no comparar sin normalizar. **Suiza** (OCPI): precios sin IVA según la especificación, con `tax_included` vacío (la fuente no lo declara aparte) y el `vat` de cada componente (8,1 %) dentro de `elements_json`; incluye tarifas en otras monedas de CPO extranjeros.
Los campos de precio son el primer componente de cada tipo; **las tarifas con franjas horarias o condiciones completas están en `elements_json`** (OCPI `elements`). Se enlazan con `static.tariff_ids`.
Los precios son los publicados por el operador; no incluyen necesariamente impuestos ni tarifas de roaming.

## `meta/ingestion_runs/date=D/*.parquet`
`run_id, ts_utc, source, layer, ok, latency_ms, http_status, records, pct_null, pct_unknown, events_written, bytes_downloaded, n_dups, n_invalid, error`.
`ts_utc` = instante tras la descarga. `pct_unknown` excluye los puntos retirados/planificados. Los ficheros anteriores al 2026-12-04 no tienen `n_dups/n_invalid` (usar `union_by_name`).

## `meta/daily_profile/source=S/date=D/profile.parquet` (y `.../source=S/month=YYYY-MM/profile.parquet`, desde 2026-12-21)
*Los meses cerrados (último día > 7 días atrás) se fusionan en un fichero mensual por fuente (`jobs.compact`, dentro de `daily.yml`); las filas llevan su `date`, así que el contenido es el mismo y los lectores deben usar la columna `date`, no la ruta. Se deduplica por `(source, date, hour)`.*
Perfil horario de un día UTC completo (derivado de los eventos; lo genera `jobs.profiles`): `source, date, hour, n, charging, available, occupied, out_of_order, unknown, operational`
(recuentos de EVSE en esa hora en punto; `operational` solo en `es_reve`, ausente en ficheros anteriores a 2026-12-05). Alimenta el patrón semanal de la web. **Una hora solo aparece si hubo una captura correcta en los 90 min anteriores (1,5 × cadencia si es mayor)**; las horas anteriores al primer keyframe del día (incluida la 00 UTC) tampoco aparecen.

## Contexto (`jobs.context`, diario)
- `context/price/zone=Z/date=D/data.parquet`: `zone, ts_utc, price_eur_mwh, resolution_min`. Precio mayorista day-ahead (Energy-Charts / SMARD, CC BY 4.0). Zonas: NL, FI, LT, FR, DE-LU, CH. No es el precio al usuario final.
- `context/weather/location=L/date=D/data.parquet`: `location, country, ts_utc, temp_c, precip_mm, wind_kmh`. Open-Meteo, una ciudad representativa por país (aproximación).
- Desde 2026-12-29 cada día se fusiona con lo ya guardado y los huecos de los últimos 30 días se vuelven a pedir. Antes, un fallo de más de 2 días dejaba un hueco y una respuesta parcial podía recortar un día.

## Limitaciones conocidas
- Alemania (`de_mobidata`): cobertura parcial (solo fuentes con tiempo real de MobiData BW), cadencia 3 h (no 15 min) y puede mezclar operadores de países vecinos.
- Alemania, método: hasta el 2026-12-29 cada captura era un barrido completo de 26–97 min con una sola hora (`ts_utc` = final), así que el estado de un punto podía ser hasta ese tiempo anterior. Desde el cambio (fecha exacta en `docs/DATA_EVENTS.md`) solo es completo el de la madrugada; los demás piden los puntos modificados desde el anterior y heredan el resto. Un punto retirado desaparece en el siguiente barrido completo (hasta 24 h después, 48 h como máximo).
- Cadencia nominal 15 min; GitHub Actions puede retrasarla.
- No hay medida de kW entregados ni de energía: son estimaciones derivadas de `CHARGING` x potencia (ver calibración en el plan del estudio).
- Cada fuente tiene su propia definición de "punto": se usa `evse_id` (EVSE), no el conector físico.


## Notas de la ronda 2026-12-05
- `meta/daily_profile`: columna `age_min` = minutos entre la hora y la última captura correcta previa. El patrón semanal de la web descarta las celdas con `age_min` > 120.
- `state/uk_feeds.json` (hora del último barrido correcto de cada operador), `state/uk_owner.json` y `state/uk_tariffs_owner.json` (operador de cada EVSE y tarifa), `state/context_days.json` (días de contexto completos).
- `state/de_mobidata_sync.json` (inicio del último barrido guardado y del último completo) y `state/de_mobidata_dups.json` (puntos que publican varias fuentes alemanas y registro que se usa). Solo se escriben si la captura se guarda bien.
- `state/missing_<fuente>.json` (solo `es_reve`, `de_mobidata`, `kr_ev`, `uk_ocpi`): EVSE ausentes en el último barrido, pendientes de confirmar. El tombstone se emite si faltan también en el siguiente (retraso de un barrido); con `FORCE_KEYFRAME=1` se emite al instante.
- Un EVSE que desaparece entre dos días no recibe tombstone: simplemente no figura en el keyframe del día nuevo. Para el estado actual use solo el último día de cada fuente.

## `de_bnetza` (catálogo del registro de la Bundesnetzagentur, desde 2026-12-21)
Solo capa `static`. **Una fila por punto de carga**: `station_id` = `Ladeeinrichtungs-ID` de la instalación; `evse_id` = la EVSE-ID del punto si el registro la informa (~36 % de los puntos), si no `DE-BNA-<Ladeeinrichtungs-ID>-<n>` (no es un identificador oficial y puede cambiar si el registro renumera). `max_power_kw` = potencia del conector (máximo si hay varios), o la de la instalación como respaldo; `access_24h`: `True` si «247», `False` si «Eingeschränkt», NULL si «Keine Angabe». El registro **solo contiene instalaciones notificadas**: el total real en Alemania es mayor. Hay ~1 % de filas duplicadas (mismo ID de instalación) que `clean_static` descarta y cuenta. No sumar con `de_mobidata` (se solapan).

## Definiciones de las medidas publicadas (web y `meta/daily_profile/`; añadido 2026-12-19)
- **Patrón semanal (`summary.weekly`):** media, por día de la semana y hora **local de cada país** (`SOURCE_TZ` en `jobs/build_site.py`, con horario de verano; cada fuente expone su `tz` en `summary.weekly`; los perfiles diarios guardados siguen en hora UTC), de los porcentajes diarios de EVSE «cargando» (o «ocupado» si la fuente no distingue; «fuera de servicio» en REVE). Es una **media simple de porcentajes diarios, sin ponderar por tamaño** ni con IC; el denominador son los EVSE con estado operativo (no cuentan `REMOVED`/`PLANNED`; sí cuentan `UNKNOWN` y `OUT_OF_ORDER`). No es «ocupación entre los disponibles».
- **Una hora entra en el perfil** solo si hubo una captura correcta en los `max(90, 1,5 × cadencia)` minutos anteriores; la web descarta además celdas con `age_min` > `max(120, 1,5 × cadencia)` (Alemania, cada 3 h: 270 min). La hora 00 UTC hereda el estado final del día anterior.
- **Rupturas de régimen:** `CHARGING_SINCE` (`jobs/build_site.py`) excluye del patrón de «cargando» los días anteriores a que la fuente lo informara (Suiza: antes del 2026-12-19 el feed OICP solo daba «ocupado», `charging`=0 no es un 0 % real).
- **Cobertura (`summary.quality`):** capturas correctas y totales por día frente a las esperadas del **día completo** (`1440 / cadencia`; el primer día de la fuente cuenta desde su primera ejecución; hoy, hasta ahora). Un día sin ninguna ejecución cuenta como 0 de N (antes se omitía). La **cobertura media** de la web limita cada día a lo esperado antes de promediar (desde el 2026-12-30): las capturas de más de un día no tapan los huecos de otro.
- **«Desconocido» en las tarjetas y la tabla de la web:** total menos libres, en uso y fuera de servicio. Incluye los puntos `OPERATIONAL` de fuentes que sí informan ocupación (en servicio, pero sin saber si están libres), con una nota con su número. En `summary.counts`, en `pct_unknown` y en el CSV siguen separados (`operational`, `unknown`).
- **Ficheros de cada publicación (`summary.files`):** nombre con hash de los `series` y `points` que corresponden a ese `summary.json`. `points` guarda la posición de la fuente en `summary.sources`, así que no deben mezclarse ficheros de dos publicaciones.
- **Pendiente:** número de muestras e intervalos de confianza por celda.
