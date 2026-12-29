# Radar de países (verificado el 2026-12-04 con peticiones reales, salvo lo marcado D = leído en documentación)

| País | Veredicto | Estático | Estado en vivo | Precios | Acceso | Notas |
|---|---|---|---|---|---|---|
| Países Bajos | FUNCIONA (integrado) | 195k EVSE | Sí, distingue CHARGING (~23 %) | 109k tarifas OCPI | Abierto | Licencia explícita no localizada: confirmar con NDW |
| Irlanda | FUNCIONA (integrado) | 4,1k EVSE | Sí, CHARGING | 144 tarifas | Abierto | CC BY 4.0 (D). Pide uso razonable |
| Finlandia | FUNCIONA (integrado) | Sí | Sí, CHARGING (25k EVSE) | Sí | Abierto (Digitraffic) | Licencia a confirmar |
| Lituania | FUNCIONA (integrado; estados por ranura). **OCPI 2.3.0 (`ev.vialietuva.lt/ocpi/2.3.0/locations`) probado el 2026-12-19: público y con `evse_id` real, pero INCOMPLETO** (1.987 de 3.344 ubicaciones incluso con `limit=5000`; paginación con solapes y vacíos); se mantiene DATEX II | Sí | Sí, CHARGING | Sí (importes sin inspeccionar) | Abierto, DATEX II XML | CC BY 4.0 (D) |
| Suiza | FUNCIONA (integrado; migrado el 2026-12-19 a OCPI 2.3, `api.emobility-prod.prometheon.bfe.admin.ch/ocpi/`) | 11,9k EVSE (10,1k con estado en vivo; antes 19,7k con el feed OICP) | Sí, CHARGING (desde 2026-12-19; antes solo Occupied) | Sí (`/ocpi/tariffs`, integradas desde 2026-12-19: 3,5k tarifas, CHF, precios sin IVA) | Abierto, sin clave (2000 peticiones/5 min por IP) | Cita de la fuente; uso comercial requiere permiso del BFE |
| España | PARCIAL (integrado vía REVE) | 44,8k EVSE (REVE `/locations`) + 36k puntos (NAP) | REVE: solo operativo/fuera de servicio (booleano, sin CHARGING) | REVE: `/connectors/tariffs` (sin integrar) | REVE con clave personal; límites 5 consultas/h por ruta + global | Sin uso comercial; citar a Red Eléctrica de España. Ver GUIDE |
| Francia | PARCIAL | 168k puntos | No | Texto libre | Abierto | Ver histórico en transport.data.gouv.fr |
| Dinamarca | PARCIAL (integrado solo Spirii, `dk_spirii`, 2026-12-22; no publicado) | Solo Spirii (abierto) | Sí, sin CHARGING | Sí (no guardados) | Resto de operadores con token de Eco-Movement | `api.spirii.com/v2/afir/`; tope 1000 ubicaciones por petición; licencia no declarada |
| Bélgica | PARCIAL | NAP fragmentado | Solo algunos CPO | Solo barómetro | DATEX II consolidado da 401 | |
| Alemania | PARCIAL (integrado vía MobiData BW: ~50k ubicaciones con estado en vivo, cada 3 h) | **Registro BNetzA integrado (`de_bnetza`, solo catálogo, 2026-12-21; CSV ~60 MB, ~214k puntos)** | Mobilithek requiere cuenta | — | | Dinámico: pendiente de registro |
| Estonia | PARCIAL | Solo Tesla (abierto) | idem | — | | |
| Luxemburgo | OK (solo red Chargy) | ~1.900 conectores | Sí | Estado OCPP | CC0 | KML de data.public.lu, sin registro |
| Austria | OK | ~43.000 puntos | Sí | DATEX II | API E-Control con clave | atribución «Datenquelle: E-Control» |
| Noruega / Suecia | PARCIAL (catálogo integrado vía NOBIL) | ~34,3k EVSE (NO) + ~66,9k EVSE (SE) | Stream WebSocket aparte en `data.enova.no` («NOBIL Real-time») | — | Clave NOBIL (catálogo, CC BY 4.0) + cuenta Enova para tiempo real | `no_nobil` y `se_nobil` diarios; NOBIL ya no cubre DK, FI, IS |
| Polonia | OK (no publicado) | ~15.000 puntos | Sí | disponible/libre | EIPA con clave | licencia no declarada |
| Eslovenia | NO | 401 Basic auth | 401 | — | Solicitud B2B | |
| Portugal | OK (integrado `pt_mobie`, 2026-12-22; no publicado) | ~20.000 puntos | Sí, CHARGING | Sí (no guardados) | Abierto, DATEX II (MOBI.E) | licencia sin confirmar |
| Italia, Grecia, Chequia, Letonia, Hungría, Croacia | NO | Sin descarga pública hallada | — | — | | Reino Unido: NCR cerrado en nov-2024; solo feeds por operador |

**Histórico público de estado: no existe en ningún país.** Todo el histórico hay que acumularlo o pedirlo a la fuente.


## Fuera de Europa y Reino Unido (investigado 2026-12-06)
- **Corea del Sur (K-eco / data.go.kr, 15076352): PREPARADA, SIN ACTIVAR.** Estado por cargador casi en directo, clave gratuita, KOGL tipo 1. Conector, sonda y workflow listos; ver `docs/KOREA_SETUP.md`.
- **Reino Unido: agregador propio ACTIVO (parcial, Eco-Movement / IONITY UK + GRIDSERVE + Shell Recharge; Ubitricity preparado).** El NCR se desmanteló el 28-11-2024 y no hay feed nacional abierto (los operadores deben publicar OCPI bajo OGL desde el 24-11-2024; Zapmap lo recopila para el Gobierno pero no lo publica abierto). Conector `uk_ocpi` activo con Eco-Movement (94 ubicaciones IONITY UK, ~968 EVSE en vivo con `CHARGING` + 3 tarifas GBP), GRIDSERVE (desde 2026-12-14: 207 ubicaciones publicadas de 240, ~2.422 EVSE, 7 tarifas GBP, cabecera `ec-subscription-key`, sin paginación, estado `OUT_OF_ORDER`) y Shell Recharge (desde 2026-12-16: 269 ubicaciones, 1.404 EVSE con 1.231 DC / 173 AC hasta 400 kW + 309 tarifas GBP, `auth: bearer`); total combinado verificado: 4.794 EVSE y 319 tarifas GBP. **Actualización 22/12/2026: el feed de Ubitricity devuelve 0 ubicaciones y 0 tarifas; conector propio listo y en pausa.** **Actualización 29/12/2026: los puntos de Ubitricity llegan ahora por la cuenta de Shell (12.900 ubicaciones en total); de ella solo se guarda Shell Recharge, y Ubitricity sigue sin capturarse.** Ubitricity queda preparado (`enabled: false`, `UK_UBITRICITY_TOKEN` configurado y verificado con 12.630 ubicaciones = 127 páginas + 8 tarifas GBP) pendiente de estrategia delta (`date_from`) o cadencia lenta; `char.gy` desactivado por 403 a IP de GitHub. Ver `docs/UK_OPERATORS.md`.
- **EE. UU. / Canadá (AFDC/NREL):** catálogo muy completo, estado en vivo casi inexistente (se empuja el estándar OCPI, aún sin feed abierto agregado).
- **Australia, Nueva Zelanda, Japón, China, India:** sin feed abierto de estado encontrado (solo datos comerciales de pago). Sin verificar a fondo.
