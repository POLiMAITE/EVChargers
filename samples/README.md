# Consultas de ejemplo (DuckDB)

Los datos en bruto son privados; estas consultas sirven sobre una copia local (`python -m jobs.backup`, carpeta `./backup`) o sobre cualquier muestra con el mismo esquema (ver `DATA_DICTIONARY.md`).

```sql
-- Eventos por país y estado normalizado
SELECT source, status, count(*) AS n
FROM read_parquet('backup/**/events/**/*.parquet', union_by_name=true)
GROUP BY ALL ORDER BY n DESC;

-- Último estado conocido por EVSE (los tombstones tienen status_raw = '__MISSING__')
SELECT * EXCLUDE rn FROM (
  SELECT *, row_number() OVER (PARTITION BY source, evse_id ORDER BY ts_utc DESC) AS rn
  FROM read_parquet('backup/**/events/**/*.parquet', union_by_name=true)
) WHERE rn = 1 AND status_raw <> '__MISSING__';
```

Notas: `OPERATIONAL` (6) solo existe en `es_reve` y no equivale a «libre». `src_ts_utc` es opcional y puede ser nulo en ficheros antiguos.
