# Copia de seguridad (regla 3-2-1) — guía de operación

**Qué hay hoy:** `python -m jobs.backup` descarga el dataset de Hugging Face a una carpeta local (**solo añade, nunca borra**), mantiene
`manifest.sha256.json`, comprueba que nada de lo anterior ha desaparecido o se ha corrompido, lee el keyframe más reciente con DuckDB y, si está
configurado, avisa a Healthchecks.io. **Qué falta (decisiones del propietario):** copia *offsite* cifrada (`restic`) y disco externo mensual.

## Uso
```
set HF_REPO=...   (en .env)
set HF_TOKEN_READ=...   (token fine-grained de SOLO LECTURA acotado a HF_REPO; si no existe se usa HF_TOKEN)
.venv\Scripts\python -X utf8 -m jobs.backup --dest "D:\Backups\EVChargers"          # diario
.venv\Scripts\python -X utf8 -m jobs.backup --dest "D:\Backups\EVChargers" --full-verify   # semanal: recalcula todos los SHA-256 de los inmutables
.venv\Scripts\python -X utf8 -m jobs.backup --dest "D:\Backups\EVChargers" --verify-only   # sin descargar
```
Códigos de salida: `0` correcto · `1` configuración/descarga · `2` integridad (falta un fichero o cambió un inmutable) · `3` la lectura DuckDB falló.
Los ficheros **inmutables** (`keyframe.parquet`, `events_*.parquet`) no pueden cambiar de tamaño ni de SHA; del resto (`state/`, `runs.parquet`, perfiles…) solo se exige que existan.

## Aviso si deja de ejecutarse (Healthchecks.io, gratuito)
1. Crear un check con **periodo 24 h y gracia 12 h** → alerta a las 36 h sin copia verificada.
2. Poner su URL de ping en `.env`: `HEALTHCHECK_URL=https://hc-ping.com/<uuid>`. La copia hace ping al terminar bien y a `<url>/fail` si falla.

## Programarla en Windows 11 sin permisos de administrador
```
schtasks /Create /SC DAILY /ST 04:30 /TN "EVChargers-Backup" /TR "\"C:\ruta\al\proyecto\.venv\Scripts\python.exe\" -X utf8 -m jobs.backup --dest \"D:\Backups\EVChargers\"" /F
```
(arranca en el directorio del proyecto con `/TR "cmd /c cd /d C:\ruta\al\proyecto && ..."` si `.env` no se encuentra). Sin guardar la contraseña del usuario, la tarea
solo corre con la sesión iniciada. En Linux: `systemd` timer diario con `ExecStart=.../python -m jobs.backup --dest /srv/backups/evchargers`.

## Pendiente (propietario)
- Elegir destino *offsite* (Backblaze B2 / almacenamiento universitario tras probar 5 min de sincronización sin admin) y cifrarlo con `restic`
  (clave operativa protegida en el equipo + clave maestra custodiada offline por ambos autores).
- Crear `HF_TOKEN_READ` (fine-grained, solo lectura, acotado a `HF_REPO`).
- Disco USB externo mensual (copia fría).
