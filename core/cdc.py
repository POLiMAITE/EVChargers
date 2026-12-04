"""Captura de cambios de estado (CDC) con keyframe diario.

No se guarda un fichero de "ultimo estado" (en un almacen versionado como Hugging Face cada version cuenta para la
cuota). El estado previo se reconstruye leyendo el keyframe del dia UTC mas sus events_*.parquet / events.parquet.
Cada ejecucion escribe SOLO los EVSE cuyo estado o codigo original cambio, y un evento "tombstone"
(status 0, status_raw "__MISSING__") para los EVSE que desaparecen del feed. La primera ejecucion de cada dia UTC
escribe un keyframe completo. Un "no evento" solo significa "sin cambios" si ingestion_runs muestra una ejecucion
correcta en esa ventana.
"""
from datetime import datetime, timezone

from . import schemas as S

MISSING_RAW = "__MISSING__"
PARTIAL_FEED_RATIO = 0.5  # un feed con menos de la mitad de los EVSE activos se rechaza (parcial/roto)


class PartialFeedError(Exception):
    pass


def diff(prev: dict, new: dict):
    """prev/new: evse_id -> (status_int, status_raw).
    Devuelve [(evse_id, status, raw)]: nuevos o con (status, raw) distinto, mas tombstones de los desaparecidos."""
    out = [(k, v[0], v[1]) for k, v in new.items() if prev.get(k) != v]
    out += [(k, 0, MISSING_RAW) for k, v in prev.items() if k not in new and v[1] != MISSING_RAW]
    return out


def part_prefix(source, country, ts: datetime) -> str:
    return f"dynamic/source={source}/country={country}/year={ts:%Y}/month={ts:%m}/day={ts:%d}/"


def load_state(storage, prefix: str) -> dict:
    """Estado vigente = keyframe + eventos del dia aplicados en orden temporal (los tombstones eliminan el EVSE)."""
    kf = storage.get(prefix + "keyframe.parquet")
    if kf is None:
        return {}
    rows = list(S.read_parquet_bytes(kf))
    for k in storage.list(prefix):
        name = k.rsplit("/", 1)[-1]
        if name == "keyframe.parquet" or not name.startswith("events"):
            continue
        rows += S.read_parquet_bytes(storage.get(k))
    rows.sort(key=lambda r: r["ts_utc"])  # sort estable: keyframe primero
    state = {}
    for r in rows:
        if r["status_raw"] == MISSING_RAW:
            state.pop(r["evse_id"], None)
        else:
            state[r["evse_id"]] = (r["status"], r["status_raw"])
    return state


def write_cycle(storage, source, country, new, run_id, ts: datetime | None = None) -> int:
    ts = ts or datetime.now(timezone.utc).replace(microsecond=0)
    prefix = part_prefix(source, country, ts)

    def mk(items):
        return [dict(evse_id=k, ts_utc=ts, status=s, status_raw=r, run_id=run_id) for k, s, r in items]

    if storage.get(prefix + "keyframe.parquet") is None:
        storage.put(prefix + "keyframe.parquet", S.to_parquet_bytes(mk((k, v[0], v[1]) for k, v in new.items()), S.EVENTS))
        return len(new)
    prev = load_state(storage, prefix)
    if prev and len(new) < PARTIAL_FEED_RATIO * len(prev):
        raise PartialFeedError(f"feed parcial: {len(new)} EVSE frente a {len(prev)} activos; no se escribe")
    changes = diff(prev, new)
    if changes:
        storage.put(f"{prefix}events_{ts:%H%M%S}.parquet", S.to_parquet_bytes(mk(changes), S.EVENTS))
    return len(changes)
