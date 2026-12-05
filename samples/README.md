# Consultas de ejemplo (DuckDB)

Los datos en bruto son privados; estas consultas sirven sobre una copia local (`python -m jobs.backup`, carpeta `./backup`) o sobre cualquier muestra con el mismo esquema (ver `DATA_DICTIONARY.md`).

```sql
-- Particiones Hive: dynamic/source=<fuente>/country=<pais>/year=/month=/day=/{keyframe,events*}.parquet
-- Eventos por fuente y estado normalizado (keyframe + eventos)
SELECT source, status, count(*) AS n
FROM read_parquet('backup/dynamic/**/*.parquet', hive_partitioning=true, union_by_name=true)
GROUP BY ALL ORDER BY n DESC;

-- Ultimo estado conocido por EVSE (el keyframe diario cuenta, los tombstones tienen status_raw = '__MISSING__')
SELECT * EXCLUDE rn FROM (
  SELECT *, row_number() OVER (PARTITION BY source, evse_id ORDER BY ts_utc DESC) AS rn
  FROM read_parquet('backup/dynamic/**/*.parquet', hive_partitioning=true, union_by_name=true)
) WHERE rn = 1 AND status_raw <> '__MISSING__';
```

Notas: una fuente no escribe tombstone al cambiar de día (el keyframe se arma solo con lo recibido), así que la segunda consulta puede incluir EVSE retirados: restrinja `day` al último día con datos (`WHERE year||month||day = (SELECT max(year||month||day) ...)`) para el «estado actual». `OPERATIONAL` (6) solo existe en `es_reve` y no equivale a «libre». `src_ts_utc` es opcional y puede ser nulo en ficheros antiguos.
