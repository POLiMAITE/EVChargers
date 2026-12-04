# Changelog (más reciente arriba)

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
