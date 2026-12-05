"""Compactacion diaria del dia anterior: fusiona events_HHMMSS.parquet -> events.parquet y los ingestion_runs del dia
en un solo fichero (menos objetos: Hugging Face recomienda pocos ficheros por repo)."""
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.parquet as pq


def _merge(storage, keys, out_key, sort_by=None):
    tables = [pq.read_table(io.BytesIO(storage.get(k))) for k in keys]
    t = pa.concat_tables(tables, promote_options="permissive")  # los ingestion_runs antiguos no tienen columnas nuevas
    if sort_by:
        t = t.sort_by(sort_by)
    buf = io.BytesIO()
    pq.write_table(t, buf, compression="zstd", compression_level=9)
    storage.put(out_key, buf.getvalue())
    for k in keys:
        if k != out_key:
            storage.delete(k)


def compact_day(storage, day: datetime, sources=None) -> int:
    if sources is None:
        from jobs.run import REGISTRY
        sources = list(REGISTRY)
    tag = f"year={day:%Y}/month={day:%m}/day={day:%d}/"
    groups = defaultdict(list)
    for src in sources:
        for k in storage.list(f"dynamic/source={src}/"):
            name = k.rsplit("/", 1)[-1]
            if tag in k and name.startswith("events"):
                groups[k.rsplit("/", 1)[0]].append(k)
    merged = 0
    for folder, keys in groups.items():
        if len(keys) == 1 and keys[0].endswith("/events.parquet"):
            continue  # ya compactado
        _merge(storage, keys, f"{folder}/events.parquet", [("ts_utc", "ascending"), ("evse_id", "ascending")])
        merged += len(keys)
    runs = storage.list(f"meta/ingestion_runs/date={day:%Y-%m-%d}/")  # incluye runs.parquet si ya existia
    if len(runs) > 1:
        _merge(storage, runs, f"meta/ingestion_runs/date={day:%Y-%m-%d}/runs.parquet", [("ts_utc", "ascending")])
        merged += len(runs)
    return merged


def compact_previous_day(storage, lookback=7):
    """Compacta los ultimos `lookback` dias completos (si un dia el proceso diario falla, el siguiente lo recupera).
    Es idempotente: los dias ya compactados no se tocan."""
    now = datetime.now(timezone.utc)
    n = sum(compact_day(storage, now - timedelta(days=i)) for i in range(1, lookback + 1))
    storage.flush()
    print(f"[compact] ficheros fusionados: {n}")
