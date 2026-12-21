"""Compactacion diaria del dia anterior: fusiona events_HHMMSS.parquet -> events.parquet y los ingestion_runs del dia
en un solo fichero (menos objetos: Hugging Face recomienda pocos ficheros por repo)."""
import io
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.parquet as pq


def _merge(storage, keys, out_key, sort_by=None, dedupe=None) -> bool:
    """Fusiona `keys` en `out_key`. Si alguno ya no existe (otro proceso lo fusiono/borro entre el listado y la lectura) NO se toca nada
    en esta pasada (la siguiente lo recoge): antes un None abortaba la compactacion del dia entera con TypeError."""
    blobs = [storage.get(k) for k in keys]
    if any(b is None for b in blobs):
        print(f"[compact] {out_key}: falta algun fichero listado; se pospone")
        return False
    tables = [pq.read_table(io.BytesIO(b)) for b in blobs]
    t = pa.concat_tables(tables, promote_options="permissive")  # los ingestion_runs antiguos no tienen columnas nuevas
    if dedupe:  # filas repetidas (mismo dia reescrito tras compactar): se conserva la ultima
        rows = {tuple(r[c] for c in dedupe): r for r in t.to_pylist()}
        t = pa.Table.from_pylist(list(rows.values()), schema=t.schema)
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


PROFILE_DAY_RE = re.compile(r"source=([^/]+)/date=(\d{4})-(\d{2})-(\d{2})/profile\.parquet$")


def compact_profiles(storage, now=None, grace_days=7) -> int:
    """Fusiona los perfiles diarios de cada MES CERRADO en un solo fichero por fuente y mes (`.../source=S/month=YYYY-MM/profile.parquet`).
    La web lee todos los perfiles en cada build: sin esto el numero de lecturas crece como fuentes x dias (~3.000 tras un ano).
    Un mes solo se compacta cuando su ultimo dia es anterior a `grace_days` (jobs.profiles reescribe los ultimos 3 dias). Idempotente; deduplica
    por (source, date, hour) por si un dia compactado se reescribe despues."""
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=grace_days)).date()
    groups = defaultdict(list)
    for k in storage.list("meta/daily_profile/"):
        m = PROFILE_DAY_RE.search(k)
        if not m:
            continue
        y, mo = int(m.group(2)), int(m.group(3))
        last_day = (date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1))
        if last_day < cutoff:
            groups[(m.group(1), y, mo)].append(k)
    merged = 0
    for (src, y, mo), keys in groups.items():
        out = f"meta/daily_profile/source={src}/month={y}-{mo:02d}/profile.parquet"
        if storage.get(out) is not None:
            keys = keys + [out]
        if _merge(storage, keys, out, [("date", "ascending"), ("hour", "ascending")], dedupe=("source", "date", "hour")):
            merged += len(keys)
    return merged


def compact_previous_day(storage, lookback=7):
    """Compacta los ultimos `lookback` dias completos (si un dia el proceso diario falla, el siguiente lo recupera).
    Es idempotente: los dias ya compactados no se tocan."""
    from jobs.run import REGISTRY
    now = datetime.now(timezone.utc)
    listings = {src: storage.list(f"dynamic/source={src}/") for src in REGISTRY}
    n = sum(compact_day(storage, now - timedelta(days=i), listings=listings) for i in range(1, lookback + 1))
    n += compact_profiles(storage, now)
    storage.flush()
    print(f"[compact] ficheros fusionados: {n}")
