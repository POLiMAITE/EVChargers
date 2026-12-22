# EV charging datalogger (Europa)

> **Documentación completa y viva: [`GUIDE.md`](GUIDE.md)** (para personas e IAs; empieza por [`AGENTS.md`](AGENTS.md)).
>
> **Web pública:** <https://polimaite.github.io/EVChargers/> (español, inglés y francés; datos agregados). Metodología, fuentes y licencias: [`metodologia.html`](https://polimaite.github.io/EVChargers/metodologia.html).

> **Todos los derechos reservados.** © 2026 Pol Mestrich Palau y Maria Teresa Sellart Garcia. El código se ve aquí por transparencia del método, pero **no se concede ninguna licencia de uso, copia, modificación ni redistribución** (ni del código ni de los datos). Los datos en bruto son privados. Para cualquier uso, contactad con los autores. Se decidirá una licencia cuando haya resultados.

Captura autónoma, en la nube, de estado y precios de puntos de recarga. Sin servidor propio:
**GitHub Actions** ejecuta los conectores y escribe **Parquet (ZSTD)** en un dataset privado de **Hugging Face**.

```
connectors/<fuente>/   un conector por fuente (aislados: si cae uno, el resto sigue)
core/                  http (reintentos, rate-limit), storage (local|S3), cdc, runlog, schemas
jobs/run.py            python -m jobs.run {dynamic|static|tariffs|compact} [--sources a,b]
site/                  la web estática (index, metodología, i18n.js: es/en/fr) que publica site.yml
.github/workflows/     dynamic (cada 15 min), reve, uk, kr, daily (estático, tarifas, compactación), site, ci
tests/                 unitarios y tests/e2e (navegador real con Playwright)
docs/                  COUNTRIES.md (radar), UK_OPERATORS.md, KOREA_SETUP.md, EMAILS.md, CHANGELOG.md
```

## Fuentes activas
| Fuente | Capas | Distingue CHARGING |
|---|---|---|
| `nl_ndw` Países Bajos | dinámico + estático + tarifas | sí |
| `ie_tii` Irlanda | dinámico + estático + tarifas | sí |
| `ch_ichtanke` Suiza | dinámico + estático + tarifas | sí (OCPI 2.3 desde 2026-12-19; antes OICP: solo Occupied) |
| `fi_digitraffic` Finlandia | dinámico + estático + tarifas | sí |
| `lt_vialietuva` Lituania | dinámico + estático | sí |
| `de_mobidata` Alemania (parcial, MobiData BW) | dinámico (cada 3 h) + estático (semanal) | sí |
| `de_bnetza` Alemania (registro de la Bundesnetzagentur) | solo estático (semanal) | n/a (catálogo, ~214k puntos) |
| `es_reve` España (Mapa REVE, Red Eléctrica) | dinámico (2 barridos/h) + estático (diario) | no (solo operativo / fuera de servicio) |
| `es_nap` España (DGT) | estático (catálogo; lo sustituye REVE en el mapa) | — |
| `fr_irve` Francia | estático + dinámico (parte de los puntos) | — |
| `lu_chargy` Luxemburgo | estático + dinámico (solo red Chargy) | — |
| `at_econtrol` Austria | estático + dinámico (cada 30 min, workflow `at`) | `AT_ECONTROL_API_KEY` |
| `pl_eipa` Polonia | estático + dinámico (cada 30 min, workflow `pl`); no se muestra en la web | `PL_EIPA_TOKEN` |
| `pt_mobie` Portugal | estático + dinámico (cada 30 min, workflow `pt`); no se muestra en la web | — |
| `dk_spirii` Dinamarca (solo Spirii) | estático + dinámico (cada 30 min, workflow `dk`); no se muestra en la web | — |
| `uk_ubitricity` Reino Unido | estático + dinámico + tarifas (workflow `ubitricity`, en pausa: feed vacío) | `UK_UBITRICITY_TOKEN` |
| `uk_ocpi` Reino Unido (parcial) | dinámico + estático, feeds OCPI de operadores (hoy char.gy; el resto, por solicitud: [`docs/UK_OPERATORS.md`](docs/UK_OPERATORS.md)) | sí |
| `kr_ev` Corea del Sur | **preparada, sin activar** (falta la clave gratuita de data.go.kr: [`docs/KOREA_SETUP.md`](docs/KOREA_SETUP.md)) | sí |

## Puesta en marcha local
```
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
set LOCAL_ONLY=1
set DATA_DIR=./data
.venv\Scripts\python -m jobs.run dynamic
.venv\Scripts\python -m pytest -q tests
```
Pruebas de navegador (opcional): `pip install playwright pytest` y `E2E_CHANNEL=chrome python -m pytest tests/e2e` (usa el Chrome instalado; en el CI corre Chromium).
Alertas: si una fuente en vivo lleva horas sin datos, un issue `alerta-datos` se abre solo (y se cierra al recuperarse).

## Despliegue en la nube (una sola vez, ~10 min)
Almacén: **dataset privado de Hugging Face** (100 GB gratis, sin tarjeta). Ejecución: **GitHub Actions**.
(Descartados: Google Drive por la autenticación frágil y Cloudflare R2 por exigir tarjeta.)
1. Cuenta en huggingface.co -> *Settings -> Access Tokens -> New token* de tipo **Write** (mejor *fine-grained* limitado a tu dataset).
2. En `.env` pon `HF_REPO=<tu-usuario>/ev-charging-data` y `HF_TOKEN=...` (el dataset privado se crea solo). **No pegues el token en chats.**
3. Comprueba: `python -m jobs.check` (escribe, lee y borra un fichero de prueba) y `python -m jobs.run dynamic`.
4. Repositorio GitHub **público** (minutos de Actions ilimitados; el codigo no lleva datos ni secretos). Sube esta carpeta.
5. En el repo: *Settings -> Secrets and variables -> Actions* -> crear `HF_REPO` y `HF_TOKEN`.
6. *Actions* -> ejecutar a mano `dynamic-15min` y `daily-static-and-compact`. Desde ahi corren solos.

### Límites a tener en cuenta
- GitHub programa los cron con retrasos y puede saltarse ejecuciones en horas de carga. No hay corrección: **`ingestion_runs` deja constancia** de cada ciclo realmente capturado, y en el análisis los huecos son `UNKNOWN`, nunca "sin cambios".
- GitHub desactiva los workflows programados tras 60 días sin actividad en el repo: haz un commit pequeño de vez en cuando (o reactívalos).
- Si necesitas cadencia exacta, alternativa: VM gratuita Always Free de Oracle Cloud con `cron`. El código es el mismo (solo cambian las variables de entorno).

## Analizar (DuckDB)
```sql
-- estado en cualquier instante: keyframe del dia + eventos hasta ese momento
SELECT * FROM read_parquet('data/dynamic/source=nl_ndw/**/*.parquet', hive_partitioning=true);
```
Ver `DATA_DICTIONARY.md`.

## Notas del almacén Hugging Face
- Cada ejecución hace **un solo commit** (los ficheros se agrupan) y la compactación diaria reduce el número de ficheros. Si el historial de commits crece mucho (>50k), se puede aplanar con `HfApi.super_squash_history`.
- Los limites de HF (cuota privada, API) cambian con el tiempo: revisa huggingface.co/docs/hub/storage-limits.
- El backend S3 (R2, B2...) sigue disponible en `core/storage.py` por si se cambia de almacén: define `S3_*` en vez de `HF_*`.
