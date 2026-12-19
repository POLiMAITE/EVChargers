# Peticiones de histórico: a quién y qué enviar

**Antes de enviar**: rellena `[NOMBRE]`, `[UNIVERSIDAD/CENTRO]`, `[CONTACTO]`. Las direcciones salen de páginas oficiales o de documentación; las marcadas
con (*) vienen de resultados de búsqueda y conviene confirmarlas en su web. No he encontrado email directo de datos para REVE/Red Eléctrica, la DGT, el BFE ni
Mobilithek: usa los formularios indicados.

## Prioridad y destinatarios
| # | Organismo | Canal | Por qué |
|---|---|---|---|
| 1 | **REVE / Red Eléctrica / MITECO** | Formulario `mapareve.es` (`/api-contacto`) y solicitud pública en datos.gob.es | Son quienes tienen el histórico de España |
| 2 | **NDW / DOT-NL** | mail@servicedeskndw.nu · formulario https://www.ndw.nu/service/contact/contactformulier-servicedesk | La mejor fuente; su FAQ dice que solo hay snapshot |
| 3 | **TII (Irlanda)** | AFIRData@tii.ie | Publican datos abiertos, avisar del uso |
| 4 | **BFE (Suiza)** | Formulario de contacto del BFE / ficha opendata.swiss | Posible histórico interno del feed |
| 5 | **Eco-Movement** | sales@eco-movement.com | Histórico comercial; pedir licencia académica |
| 6 | **ElaadNL** | info@elaad.nl | Sesiones reales para calibrar kWh |
| 7 | **transport.data.gouv.fr (PAN)** | contact@transport.data.gouv.fr (*) o botón "Demander de l'aide" | Existe "Ressources historisées" del IRVE; la base antigua se borra el 31/12/2026 |
| 8 | **Mobilithek (DE)** | Formulario de soporte https://mobilithek.info/help | Pedir cómo suscribirse al dinámico |
| 9 | **Reino Unido (OZEV)** | consumerofferconsult@ozev.gov.uk (*) | Archivo del NCR cerrado, "bajo petición" |

## Plantilla en español (REVE / Red Eléctrica / MITECO / DGT)
**Asunto:** Solicitud de datos históricos de estado y precios de puntos de recarga (uso académico)

Buenos días:

Soy [NOMBRE], investigador/a en [UNIVERSIDAD/CENTRO]. Estamos preparando un estudio sobre disponibilidad, ocupación y precios de la recarga de vehículos eléctricos en España y Europa, con intención de publicarlo.

Hemos solicitado acceso a la API de Mapa REVE. Les escribo para consultar:
1. ¿Conservan histórico de estado (disponible/ocupado/cargando/fuera de servicio) y de precios por punto de recarga? ¿Desde qué fecha y con qué frecuencia?
2. ¿Pueden cedernos ese histórico, o una extracción agregada, para uso de investigación? ¿Con qué licencia o condiciones?
3. Si no existe, ¿qué política de uso y qué límites aplican si guardamos nosotros capturas periódicas de la API y publicamos resultados agregados?

Quedo a su disposición para detallar el proyecto. Muchas gracias.
[NOMBRE] · [CONTACTO]

## Template in English (NDW, TII, ElaadNL, BFE, Mobilithek, OZEV)
**Subject:** Request: historical charging-point status and tariff data (academic research)

Dear NDW/TII/... team,

I am [NAME], a researcher at [UNIVERSITY]. We are studying availability, occupancy and pricing of public EV charging across Europe, with the aim of publishing the results.

We currently poll your open feed ([URL]) at a low frequency (every 15 minutes) and would like to ask:
1. Do you keep historical archives of EVSE status and tariffs (even internally)? Since when, and at what time resolution?
2. Would you be able to share them for research purposes, and under what licence/conditions?
3. Is it acceptable to store our own captures and publish aggregated results and derived data? Please confirm the applicable licence and attribution requirements.

Thank you very much for your help.
[NAME] · [CONTACT]

## Eco-Movement (comercial)
Mismo texto en inglés, sustituyendo el punto 1 por: "Do you offer a historical dataset of EVSE availability and prices for [countries], and is there an academic licence or pricing?"

## Francia (en francés, breve)
**Objet :** Historique du dataset IRVE (usage recherche)
Bonjour, je souhaite savoir si l'historique de la Base nationale des IRVE (« ressources historisées ») est accessible en téléchargement avant la suppression de l'ancienne base le 31/12/2026, et s'il existe un historique de l'état/disponibilité des points de recharge. Usage : étude académique, publication de résultats agrégés. Merci. [NOM]

## Peticiones de acceso / aclaración (añadidas 2026-12-19, tras la auditoría)
| # | Organismo | Canal | Qué pedir |
|---|---|---|---|
| A | **Via Lietuva (Lituania)** | formulario de `ev.vialietuva.lt` («Join» / contacto) | Su endpoint OCPI 2.3.0 (`/ocpi/2.3.0/locations`) devuelve solo ~1.990 de las 3.344 ubicaciones (`X-Total-Count`), con páginas solapadas y vacías a partir de `offset`≈2100, y un `Link` mal formado. Preguntar si es un fallo conocido; con un catálogo completo por OCPI se resolvería el problema de las «ranuras» del feed DATEX II. |
| B | **UDT / EIPA (Polonia)** | eipa@udt.gov.pl | La documentación de la API REST solo se entrega con la cuenta de operador. Pedir el enlace a la especificación y las condiciones de reutilización (licencia) del estado y precios de acceso público; el secreto `PL_EIPA_TOKEN` ya existe en GitHub pero no se sabe a qué API corresponde. |
| C | **Eco-Movement (Bélgica)** | sales@eco-movement.com (o su soporte NAP) | El NAP belga (`nap-be.eco-movement.com/datex2/v1/locations`, CC BY 4.0, 1000 ubicaciones por página, «CPO seleccionados») devuelve 401 sin credenciales. Preguntar si el token que ya tenéis para el Reino Unido (PCPR) sirve o cómo obtener acceso de lectura. |
