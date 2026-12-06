# Corea del Sur: cómo activar la fuente (preparada, sin activar)

**Fuente:** K-eco (Agencia de Medio Ambiente de Corea), API «Información de estaciones de carga de vehículos eléctricos» en data.go.kr
(dataset 15076352). **Licencia:** KOGL tipo 1 (uso libre con atribución de la fuente). **Coste:** gratis. **Datos:** instantánea de todos los
cargadores con `stat` (estado) y `statUpdDt` (hora del último cambio, hora de Corea), ubicación, operador y tipo. Unos 40 páginas de 9.999 filas.

## Estado del código (ya hecho)
- Conector `connectors/kr_ev/` (XML, paginación, errores de la pasarela, KST→UTC, `confirm_missing`, 99,5 % de completitud) con 6 tests.
- Registrado como fuente `slow` (no entra en los ciclos por defecto), con enfriamiento ante cuota agotada.
- Workflow `.github/workflows/kr.yml` **solo manual** (sin cron).
- La web **oculta Corea** hasta que tenga una primera captura correcta.
- `probes/kr_probe.py` para verificar la API real sin guardar nada.

## Pasos para activarla (los tuyos son 1, 2 y 5)
1. **Clave:** entra en <https://www.data.go.kr> (registro gratuito), busca «한국환경공단_전기자동차 충전소 정보» (15076352), pulsa **활용신청** (solicitud de uso) y copia la
   «일반 인증키 (Decoding)». Puede tardar de minutos a unas horas en activarse; hasta entonces la API responde «clave no registrada».
2. Ponla en `.env` como `KR_API_KEY=` y, para GitHub, crea el secreto `KR_API_KEY`.
3. **Sonda:** `.venv/Scripts/python -X utf8 probes/kr_probe.py`. Comprueba (a) que la clave funciona, (b) el significado real de `stat`
   (la página del dataset no lo lista; `mapping.yaml` usa 1 comunicación, 2 libre, 3 cargando, 4 suspendido, 5 mantenimiento, 9 desconocido),
   (c) si hay campo `output` (kW), (d) `totalCount` y el tiempo de respuesta. Pásame la salida y ajusto lo que haga falta.
4. **Primera captura:** Actions → `kr` → Run workflow (capa `static`, después `dynamic`). Mira `ingestion_runs`.
5. **Activar:** descomenta el `schedule` de `kr.yml` (cada 2 h). La cuota diaria de data.go.kr no figura en la página: si aparece el error 22,
   el enfriamiento espera a la hora siguiente; se ajusta la cadencia.
6. **Web y textos (lo hago yo al activarla):** nombre y fila de licencia en `i18n.js` (KOGL 1, atribución a K-eco), nota en la metodología
   y revisión de los textos que dicen «Europa» (el título, la descripción, el mapa).

## Límites conocidos
- `getChargerStatus` solo devuelve cambios de los últimos 1–10 min, no una instantánea, por eso no se usa.
- Corea distingue «cargando» (stat 3) de «libre» (2); no distingue «ocupado sin cargar».
- Sin verificar con datos reales: ver paso 3.
