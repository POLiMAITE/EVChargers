"""Compactacion diaria del dia anterior: fusiona events_HHMMSS.parquet -> events.parquet y los ingestion_runs del dia
en un solo fichero (menos objetos: Hugging Face recomienda pocos ficheros por repo)."""
import io
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.parquet as pq


def _merge(storage, keys, out_key, sort_by=None) -> bool:
    """Fusiona `keys` en `out_key`. Si alguno ya no existe (otro proceso lo fusiono/borro entre el listado y la lectura) NO se toca nada
    en esta pasada (la siguiente lo recoge): antes un None abortaba la compactacion del dia entera con TypeError."""
    blobs = [storage.get(k) for k in keys]
    if any(b is None for b in blobs):
        print(f"[compact] {out_key}: falta algun fichero listado; se pospone")
        return False
    tables = [pq.read_table(io.BytesIO(b)) for b in blobs]
    t = pa.concat_tables(tables, promote_options="permissive")  # los ingestion_runs antiguos no tienen columnas nuevas
    if sort_by:
        t = t.sort_by(sort_by)
    buf = io.BytesIO()
    pq.write_table(t, buf, compression="zstd", compression_level=9)
    storage.put(out_key, buf.getvalue())
    for k in keys:
        if k != out_key:
            storage.delete(k)
    return True


def compact_day(storage, day: datetime, sources=None, listings=None) -> int:
    """listings: {fuente: [claves]} ya leido (compact_previous_day lista UNA vez por fuente en vez de una por dia)."""
    if sources is None:
        from jobs.run import REGISTRY
        sources = list(REGISTRY)
    tag = f"year={day:%Y}/month={day:%m}/day={day:%d}/"
    groups = defaultdict(list)
    for src in sources:
        for k in (listings[src] if listings and src in listings else storage.list(f"dynamic/source={src}/")):
            name = k.rsplit("/", 1)[-1]
            if tag in k and name.startswith("events"):
                groups[k.rsplit("/", 1)[0]].append(k)
    merged = 0
    for folder, keys in groups.items():
        if len(keys) == 1 and keys[0].endswith("/events.parquet"):
            continue  # ya compactado
        if _merge(storage, keys, f"{folder}/events.parquet", [("ts_utc", "ascending"), ("evse_id", "ascending")]):
            merged += len(keys)
    runs = storage.list(f"meta/ingestion_runs/date={day:%Y-%m-%d}/")  # incluye runs.parquet si ya existia
    if len(runs) > 1:
        if _merge(storage, runs, f"meta/ingestion_runs/date={day:%Y-%m-%d}/runs.parquet", [("ts_utc", "ascending")]):
            merged += len(runs)
    return merged


def compact_previous_day(storage, lookback=7):
    """Compacta los ultimos `lookback` dias completos (si un dia el proceso diario falla, el siguiente lo recupera).
    Es idempotente: los dias ya compactados no se tocan."""
    from jobs.run import REGISTRY
    now = datetime.now(timezone.utc)
    listings = {src: storage.list(f"dynamic/source={src}/") for src in REGISTRY}
    n = sum(compact_day(storage, now - timedelta(days=i), listings=listings) for i in range(1, lookback + 1))
    storage.flush()
    print(f"[compact] ficheros fusionados: {n}")
