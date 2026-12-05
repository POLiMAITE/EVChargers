# Disparador externo para la captura de 15 minutos

**Problema medido (2026-12-04):** el `cron` de GitHub Actions es «mejor esfuerzo». En las primeras 80 minutos del repo solo se
ejecutó 1 de ~5 capturas programadas. En repos con poca actividad GitHub retrasa o se salta muchas ejecuciones. La web
(«Calidad de los datos») lo muestra como cobertura baja. Para el estudio conviene una cadencia fiable.

**Solución gratuita:** un servicio de cron externo llama a la API de GitHub para lanzar `dynamic.yml` cada 15 minutos
(`workflow_dispatch`). El cron interno sigue como respaldo; `concurrency` evita solapes. Desde 2026-12-05 el cron interno ya hace 2 capturas por ejecución (`2,32 * * * *`); las ejecuciones lanzadas por `workflow_dispatch` hacen **1**, así que el disparador externo no duplica capturas.

## Pasos (los hace el propietario; el token NO se pega en ningún chat)
1. GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → *Generate new token*.
   - Repository access: solo `POLiMAITE/EVChargers`. Permissions → Repository → **Actions: Read and write**. Caducidad: 1 año.
2. Crea una cuenta gratuita en https://cron-job.org y un *cronjob* nuevo:
   - URL: `https://api.github.com/repos/POLiMAITE/EVChargers/actions/workflows/dynamic.yml/dispatches`
   - Método: **POST**; cuerpo: `{"ref":"main"}`
   - Cabeceras: `Authorization: Bearer <TOKEN>`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`,
     `User-Agent: evcharging-trigger`, `Content-Type: application/json`
   - Frecuencia: cada 15 minutos. Respuesta correcta: HTTP **204**.
3. Comprueba en la pestaña Actions que aparecen ejecuciones con evento `workflow_dispatch` cada 15 min.
4. Anota la fecha de caducidad del token y renuévalo antes (si caduca, el respaldo vuelve a ser solo el cron interno).

Alternativa sin servicios externos: ninguna fiable y gratuita; no se recomienda dejar un job de 6 h en bucle (uso discutible de Actions).
