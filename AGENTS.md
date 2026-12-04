# AGENTS.md — léeme primero (IA o persona)

Proyecto: **datalogger autónomo de puntos de recarga de vehículos eléctricos en Europa**, con web pública y base de datos
para un estudio académico. Repo: `github.com/POLiMAITE/EVChargers`. Datos: dataset **privado** de Hugging Face
(`HF_REPO`, ver `.env.example`).

## Orden de lectura
1. **`GUIDE.md`**: qué se ha hecho, cómo funciona, decisiones y por qué, estado actual y pendientes.
2. `DATA_DICTIONARY.md`: esquema exacto de los datos.
3. `docs/COUNTRIES.md`: qué países/fuentes funcionan y cuáles no (verificado con peticiones reales).
4. `docs/CHANGELOG.md`: historial cronológico. `docs/AUDIT_*.md`: auditorías y pendientes.

## Reglas de trabajo (obligatorias)
- **Mantén la documentación al día.** Al terminar cualquier cambio: añade una entrada en `docs/CHANGELOG.md` y actualiza
  `GUIDE.md` (secciones «Estado actual» y «Pendientes») y, si cambia el esquema, `DATA_DICTIONARY.md`.
- **Nunca** subas ni escribas en el repo secretos (`.env`, tokens `hf_…`, claves de Cloudflare/GitHub). Si un secreto
  aparece en un chat o log, hay que **revocarlo/rotarlo**. Los secretos viven solo en `.env` (local, ignorado por git) y en
  *GitHub → Settings → Secrets* (`HF_REPO`, `HF_TOKEN`).
- **Rigor científico:** no inventes datos. Conserva siempre el código original de estado (`status_raw`); un código no
  mapeado es `UNKNOWN`. Distingue lo medido de lo estimado.
- **Respeta los límites y licencias de cada fuente** (rate limits, atribución). REVE: máximo 5 peticiones/hora.
- Cada fuente es un conector aislado: un fallo en uno no debe parar a los demás.
- Verifica antes de afirmar: ejecuta `python -m pytest -q tests` y, si tocas conectores, una captura real.
- Entorno del propietario: Windows 11, sin permisos de administrador hasta nuevo aviso (no se puede instalar `gh`).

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
