# Changelog (más reciente arriba)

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
