# Reino Unido: agregador propio de feeds OCPI de operadores

**Por qué un agregador propio:** el Registro Nacional de Puntos de Recarga (NCR) se cerró el 28-11-2024. Desde el 24-11-2024 las
*Public Charge Point Regulations 2023* (SI 2023/1168) obligan a cada operador a publicar gratis, en formato legible por máquina y
con licencia abierta (OGL), los datos de ubicación y disponibilidad (OCPI 2.2.1). No hay un feed nacional abierto: el Departamento de
Transporte contrató a Zapmap, que recopila los datos para el Gobierno y los vende a la industria (Zapmap Insights), no los publica abiertos.

**Estado:** conector `uk_ocpi` hecho y probado (`tests/test_uk.py`), web que oculta el Reino Unido hasta la primera captura correcta y workflow `uk.yml`
**PAUSADO desde 2026-12-07**: char.gy responde 403 a las IP de GitHub Actions desde la primera petición (desde otras IP responde 200), así que
cada ejecución fallaba. Para reactivarlo: descomentar el `schedule` de `uk.yml` cuando haya un feed que funcione desde GitHub (acceso concedido por un
operador o un permiso de char.gy). Mientras, se puede lanzar a mano. Se muestra como **«Reino Unido (parcial)»** porque solo cubre los operadores con feed.

## Feeds
La lista vive en `connectors/uk_ocpi/feeds.yaml` (un feed = una entrada; `enabled: true` + `url`). Las claves **nunca** van en el repositorio:
cada feed lee su clave de una variable `UK_<OPERADOR>_TOKEN` (en `.env` y como secreto de GitHub).

| Operador | Estado | Acceso |
|---|---|---|
| **char.gy** | ✅ activo | Abierto sin credenciales (~6.200 ubicaciones, 1 vía pública urbana en farolas). Estado por EVSE con valores OCPI y uno propio, `WORKING` (**sin verificar**: se guarda como UNKNOWN). |
| Eco-Movement (PCPR API) | ⏳ por pedir | `open-chargepoints.com/api/ocpi/cpo/2.2.1/locations/` responde 401 sin token. Recoge a varios operadores (BP Pulse, Shell Recharge…); cobertura por verificar. |
| GRIDSERVE | ⏳ por pedir | Formulario con nombre, correo y propósito: <https://www.gridserve.com/open-data/> |
| GeniePoint, MFG EV Power, IONITY, Blink UK, Shell Recharge (+ubitricity), BP Pulse, Clenergy EV, Go Zero | ⏳ por pedir | Formulario o correo en la página de cada operador (URLs en `feeds.yaml`) |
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
