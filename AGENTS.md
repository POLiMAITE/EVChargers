# AGENTS.md — léeme primero (IA o persona)

Proyecto: **datalogger autónomo de puntos de recarga de vehículos eléctricos en Europa**, con web pública y base de datos
para un estudio académico. Repo: `github.com/POLiMAITE/EVChargers`. Datos: dataset **privado** de Hugging Face
(`HF_REPO`, ver `.env.example`).

## Orden de lectura
0. **`docs/HANDOFF.md`**: traspaso completo (arquitectura, workflows, fuentes, web, decisiones, trampas, pendientes con dueño). `docs/PROMPT_ANTIGRAVITY.md`: prompt de arranque para equipos de agentes.
1. **`GUIDE.md`**: qué se ha hecho, cómo funciona, decisiones y por qué, estado actual y pendientes.
2. `DATA_DICTIONARY.md`: esquema exacto de los datos.
3. `docs/COUNTRIES.md`: qué países/fuentes funcionan y cuáles no (verificado con peticiones reales).
4. `docs/CHANGELOG.md`: historial cronológico. `docs/AUDIT_*.md`: auditorías y pendientes.

## Reglas de trabajo (obligatorias)
- **Mantén la documentación al día.** Al terminar cualquier cambio: añade una entrada en `docs/CHANGELOG.md` y actualiza
  `GUIDE.md` (secciones «Estado actual» y «Pendientes») y, si cambia el esquema, `DATA_DICTIONARY.md`.
- **Nunca** subas ni escribas en el repo secretos (`.env`, tokens `hf_…`, claves de Cloudflare/GitHub). Si un secreto
  aparece en un chat o log, hay que **revocarlo/rotarlo**. Los secretos viven solo en `.env` (local, ignorado por git) y en
  *GitHub → Settings → Secrets* (`HF_REPO`, `HF_TOKEN`, `REVE_API_KEY`, `_2`, `_3`). No imprimas claves completas ni las pegues en mensajes.
- **Rigor científico:** no inventes datos. Conserva siempre el código original de estado (`status_raw`); un código no
  mapeado es `UNKNOWN`. Distingue lo medido de lo estimado.
- **Respeta los límites y licencias de cada fuente** (rate limits, atribución). REVE: clave personal, sin uso comercial; ante un 429 no se reintenta ni se cambia de clave. No sondees APIs en bucle (los WAF bloquean).
- **Derechos:** el repositorio es público pero **sin licencia (todos los derechos reservados)** y los datos en bruto son privados, por decisión de los autores (Pol Mestrich Palau y Maria Teresa Sellart Garcia). No cambies visibilidad ni licencia, no compartas datos y no fusiones PR de terceros sin permiso explícito. **No lo pases a privado**: pararía la captura y la web (ver `docs/HANDOFF.md` §10).
- **Producción = workflows de GitHub.** Cambios pequeños, con tests, un push cada vez y **espera al CI en verde** (`gh run list --workflow ci`).
- **`gh` ya está instalado** (cuenta activa `POLiMAITE`; no toques la segunda cuenta sin permiso). Herramientas de operación en `tools/` (`python -m tools.health`, `tools.dev_site`, `tools/live_axe.py`).
- Cada fuente es un conector aislado: un fallo en uno no debe parar a los demás.
- Verifica antes de afirmar: ejecuta `python -m pytest -q tests` y, si tocas conectores, una captura real.
- Entorno del propietario: Windows 11, **sin permisos de administrador** (instala solo en carpetas de usuario; herramientas portables en `~/bin (carpeta de usuario)`).

## Comandos rápidos
**Importante:** para pruebas locales define `LOCAL_ONLY=1`; con las credenciales de `.env`, `jobs.run` escribe en el dataset REAL.
```
set LOCAL_ONLY=1
.venv\Scripts\python -m pytest -q tests
.venv\Scripts\python -m jobs.check                # comprueba el almacén (Hugging Face)
.venv\Scripts\python -m jobs.run dynamic          # captura de estado
.venv\Scripts\python -m jobs.build_site --out site_out   # genera la web
```
Nota Windows: usar `python -X utf8` cuando se impriman acentos; el shell Git Bash falla con comillas anidadas en heredocs
largos (usar la herramienta de escritura de ficheros).
Pruebas de navegador: `pip install playwright pytest` y `E2E_CHANNEL=chrome python -m pytest tests/e2e`.
