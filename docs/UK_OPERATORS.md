# Reino Unido: agregador propio de feeds OCPI de operadores

**Por qué un agregador propio:** el Registro Nacional de Puntos de Recarga (NCR) se cerró el 28-11-2024. Desde el 24-11-2024 las
*Public Charge Point Regulations 2023* (SI 2023/1168) obligan a cada operador a publicar gratis, en formato legible por máquina y
con licencia abierta (OGL), los datos de ubicación y disponibilidad (OCPI 2.2.1). No hay un feed nacional abierto: el Departamento de
Transporte contrató a Zapmap, que recopila los datos para el Gobierno y los vende a la industria (Zapmap Insights), no los publica abiertos.

**Estado:** conector `uk_ocpi` activo (`tests/test_uk.py`) y workflow `uk.yml` **REACTIVADO el 2026-12-09** con **Eco-Movement (IONITY UK)** (dinámico 2 barridos/h, estático y tarifas GBP diarios), **GRIDSERVE activado el 2026-12-14** (207 ubicaciones publicadas de 240, ~2.400 EVSE con potencia hasta 400 kW DC, 7 tarifas GBP; auth `header` con `ec-subscription-key` = `UK_GRIDSERVE_TOKEN`; `paginate: false`: una sola petición sin `offset`/`limit`, lista JSON en la raíz; estados con guiones bajos, `OUT_OF_ORDER`, ya mapeado) y **Shell Recharge activado el 2026-12-16** (269 ubicaciones, 1.404 EVSE: 1.231 DC / 173 AC hasta 400 kW, 309 tarifas GBP; Eco-Movement PCPR API con `auth: bearer` = `UK_SHELL_TOKEN`). **Ubitricity** queda preparado (`enabled: false`, secreto `UK_UBITRICITY_TOKEN` ya configurado y verificado con 12.630 ubicaciones = 127 páginas + 8 tarifas GBP; pausado porque un barrido completo supera 13 min por el límite por minuto de `open-chargepoints.com` y se decidirá si activarlo por delta `date_from` o en conector lento aparte). `char.gy` queda `enabled: false` en `feeds.yaml` porque responde 403 a las IP de GitHub Actions desde el 2026-12-07. Se muestra como **«Reino Unido (parcial)»** porque solo cubre los operadores con feed activo.

## Feeds
La lista vive en `connectors/uk_ocpi/feeds.yaml` (un feed = una entrada; `enabled: true` + `url`). Las claves **nunca** van en el repositorio:
cada feed lee su clave de una variable `UK_<OPERADOR>_TOKEN` (en `.env` y como secreto de GitHub).

| Operador | Estado | Acceso |
|---|---|---|
| **char.gy** | ⏸ desactivado | Abierto sin credenciales (~6.200 ubicaciones), pero responde 403 a las IP de GitHub Actions; reactivar solo si char.gy autoriza esas IP. |
| **Eco-Movement (PCPR API — IONITY UK)** | ✅ activo | `open-chargepoints.com/api/ocpi/cpo/2.2.1/locations/` y `/tariffs/` con `auth: token_raw` (`Authorization: Token <clave>` sin Base64). Verificado 2026-12-09: 91 ubicaciones IONITY UK (~942 EVSE en vivo con `CHARGING`) + 3 tarifas GBP. |
| GRIDSERVE | ✅ activo (2026-12-14) | `https://api.gridserve.com/ocpi/v1/locations` y `/tariffs`; cabecera `ec-subscription-key` (`UK_GRIDSERVE_TOKEN`); sin paginación |
| **Shell Recharge** | ✅ activo (2026-12-16) | `open-chargepoints.com/api/ocpi/cpo/2.2.1/locations/` y `/tariffs/` con `auth: bearer` (`UK_SHELL_TOKEN`). Verificado: 269 ubicaciones (1.404 EVSE, 1.231 DC / 173 AC hasta 400 kW) + 309 tarifas GBP (`party_id=TNM`). **Desde 2026-12-23 la cuenta devuelve también Ubitricity** (12.900 ubicaciones, mismo `party_id`): se usa `limit: 1000` (13 páginas; con 100 daba 429 siempre) y `operators: ["Shell Recharge"]`. Las tarifas de Ubitricity (~8) sí entran en el fichero de tarifas: no llevan operador. |
| **Ubitricity** | ⏸ preparado (2026-12-16) | Mismo endpoint Eco-Movement PCPR con `auth: bearer` (`UK_UBITRICITY_TOKEN`). Verificado HTTP 200 (12.630 ubicaciones, 127 págs + 8 tarifas GBP; `date_from` funciona), pausado. **Desde 2026-12-22 su propia cuenta devuelve 0 ubicaciones; sus ~12.600 llegan por la de Shell** (`operator.name = "Ubitricity"`). Para activarlo: usar `UK_SHELL_TOKEN`, `limit: 1000` y `operators: ["Ubitricity"]`. |
| GeniePoint, MFG EV Power, IONITY, Blink UK, BP Pulse, Clenergy EV, Go Zero | ⏳ por pedir | Formulario o correo en la página de cada operador (URLs en `feeds.yaml`) |
| Osprey | ⏳ por pedir | URL y credenciales «Basic» bajo petición por correo |
| InstaVolt, Tesla Supercharger | ⏳ por pedir | Sin página pública: correo |
| Pod Point | ✖ | Responde 401 a anónimos y no publica política de acceso |

## Cómo añadir un operador (cuando te conceda acceso)
1. Pon la clave en `.env` (`UK_<OPERADOR>_TOKEN=`) y crea el secreto en GitHub; añade la variable al bloque `env` de `.github/workflows/uk.yml`.
2. En `feeds.yaml`: `enabled: true` y la `url` que te den (el endpoint OCPI `locations`).
3. `.venv/Scripts/python -X utf8 probes/uk_probe.py` (pide solo 1 página por feed) y revisa los estados vistos frente a `mapping.yaml`.
4. Dime y lo reviso; el punto duplicado entre operadores se descarta por `(party_id, id)`.

**Limitación conocida:** si un feed falla, falla todo el barrido (así los EVSE de un operador que no respondió no se marcan como desaparecidos).
Con muchos operadores convendrá aislar fallos por feed.

## Plantilla de solicitud (inglés; sustituye lo que está entre corchetes)
> **Subject:** Open data request under the Public Charge Point Regulations 2023 (OCPI 2.2.1 locations/availability)
>
> Hello,
>
> I run a non-commercial academic study of the availability of public EV charge points in Europe
> (open code and methodology: https://github.com/POLiMAITE/EVChargers, results: https://polimaite.github.io/EVChargers/).
> Under the Public Charge Point Regulations 2023 (SI 2023/1168) your network must publish location and real-time availability data as open data.
> Could you please send me read-only access to your OCPI 2.2.1 `locations` feed (endpoint URL and credentials, if any), and confirm
> (1) that the data is published under the Open Government Licence, so I can show aggregated figures with attribution to [operator],
> and (2) any rate limits you ask for? I plan to poll about every 30 minutes, with a 2-second pause between pages.
>
> Thank you,
> [name] — [email]
