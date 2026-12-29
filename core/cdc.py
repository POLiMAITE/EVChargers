"""Captura de cambios de estado (CDC) con keyframe diario.

No se guarda un fichero de "ultimo estado" (en un almacen versionado como Hugging Face cada version cuenta para la
cuota). El estado previo se reconstruye leyendo el keyframe del dia UTC mas sus events_*.parquet / events.parquet.
Cada ejecucion escribe SOLO los EVSE cuyo estado o codigo original cambio, y un evento "tombstone"
(status 0, status_raw "__MISSING__") para los EVSE que desaparecen del feed. La primera ejecucion de cada dia UTC
escribe un keyframe completo. Un "no evento" solo significa "sin cambios" si ingestion_runs muestra una ejecucion
correcta en esa ventana.
"""
import json
import os
from datetime import datetime, timedelta, timezone

from . import schemas as S

MISSING_RAW = "__MISSING__"
STALE_RAW = "__STALE__"  # la fuente sigue activa pero su operador lleva demasiado sin responder: estado desconocido, no heredado
PARTIAL_FEED_RATIO = 0.5  # un feed con menos de la mitad de los EVSE activos se rechaza (parcial/roto)


class PartialFeedError(Exception):
    pass


def diff(prev: dict, new: dict):
    """prev/new: evse_id -> (status_int, status_raw[, src_ts]). Solo (status, raw) decide si hay cambio; src_ts es un
    dato opcional que acompana al evento (instante del ultimo cambio declarado por la fuente).
    Devuelve [(evse_id, status, raw, src_ts)]: nuevos o con (status, raw) distinto, mas tombstones de los desaparecidos."""
    out = [(k, v[0], v[1], v[2] if len(v) > 2 else None) for k, v in new.items() if prev.get(k) != v[:2]]
    out += [(k, 0, MISSING_RAW, None) for k, v in prev.items() if k not in new and v[1] != MISSING_RAW]
    return out


def part_prefix(source, country, ts: datetime) -> str:
    return f"dynamic/source={source}/country={country}/year={ts:%Y}/month={ts:%m}/day={ts:%d}/"


MERGE_AT = 8  # al llegar a este numero de ficheros de eventos del dia se fusionan en uno (acota las lecturas por ciclo)


def _load_rows(storage, prefix):
    """(filas del keyframe, filas de eventos ordenadas por ts, claves de ficheros de eventos). Vacio si no hay keyframe."""
    kf = storage.get(prefix + "keyframe.parquet")
    if kf is None:
        _assert_no_keyframe(storage, prefix)
        return [], [], []
    ev, keys = [], []
    for k in storage.list(prefix):
        name = k.rsplit("/", 1)[-1]
        if name == "keyframe.parquet" or not name.startswith("events"):
            continue
        data = storage.get(k)
        if data is None:  # la compactacion pudo fusionar y borrar este fichero entre el listado y la lectura
            continue
        keys.append(k)
        ev += S.read_parquet_bytes(data)
    ev.sort(key=lambda r: r["ts_utc"])
    return list(S.read_parquet_bytes(kf)), ev, keys


def _fold(rows) -> dict:
    state = {}
    for r in rows:
        if r["status_raw"] == MISSING_RAW:
            state.pop(r["evse_id"], None)
        else:
            state[r["evse_id"]] = (r["status"], r["status_raw"])
    return state


def load_state(storage, prefix: str) -> dict:
    """Estado vigente = keyframe + eventos del dia aplicados en orden temporal (los tombstones eliminan el EVSE)."""
    kf, ev, _ = _load_rows(storage, prefix)
    return _fold(kf + ev)


def _assert_no_keyframe(storage, prefix):
    """Un keyframe que el listado ve pero no se descarga (404 transitorio, carrera con compact) NO es 'sin keyframe': reescribir uno nuevo
    haria retroceder el estado (los eventos previos se reaplicarian encima). Solo se consulta el listado cuando falta, es decir, en la 1.a captura del dia."""
    if prefix + "keyframe.parquet" in storage.list(prefix):
        raise RuntimeError(f"{prefix}keyframe.parquet aparece en el listado pero no se pudo leer; no se reescribe (se reintenta en el proximo ciclo)")


def forced() -> bool:
    """FORCE_KEYFRAME=1: la fuente cambio de verdad y el recuento nuevo es el correcto."""
    return os.getenv("FORCE_KEYFRAME") == "1"


def _confirm_missing(storage, source, changes) -> list:
    """Fuentes paginadas sobre datos que cambian: un EVSE que falta UN solo barrido puede ser una pagina desplazada.
    Solo se emite su tombstone si tambien faltaba en el barrido anterior (el candidato se guarda en state/)."""
    key = f"state/missing_{source}.json"
    raw = storage.get(key)
    pending = set(json.loads(raw)) if raw else set()
    gone = {c[0] for c in changes if c[2] == MISSING_RAW}
    confirmed = gone & pending
    if gone - confirmed or pending:
        storage.put(key, json.dumps(sorted(gone - confirmed)).encode())
    return [c for c in changes if c[2] != MISSING_RAW or c[0] in confirmed]


def write_cycle(storage, source, country, new, run_id, ts: datetime | None = None, confirm_missing: bool = False) -> int:
    ts = ts or datetime.now(timezone.utc).replace(microsecond=0)
    prefix = part_prefix(source, country, ts)

    def mk(items):
        return [dict(evse_id=k, ts_utc=ts, status=s, status_raw=r, run_id=run_id, src_ts_utc=st)
                for k, s, r, st in items]

    if storage.get(prefix + "keyframe.parquet") is None:
        _assert_no_keyframe(storage, prefix)
        # el keyframe fija la linea base del dia: tampoco se acepta un feed parcial frente al estado final de ayer
        # FORCE_KEYFRAME=1: la fuente cambio de verdad (purga, nuevo feed) y el nuevo recuento es el correcto
        yesterday = {} if forced() else load_state(storage, part_prefix(source, country, ts - timedelta(days=1)))
        if yesterday and len(new) < PARTIAL_FEED_RATIO * len(yesterday):
            raise PartialFeedError(f"keyframe parcial: {len(new)} EVSE frente a {len(yesterday)} de ayer; no se escribe (si el cambio es real: FORCE_KEYFRAME=1)")
        storage.put(prefix + "keyframe.parquet", S.to_parquet_bytes(mk((k, v[0], v[1], v[2] if len(v) > 2 else None) for k, v in new.items()), S.EVENTS))
        return len(new)
    kf, ev, keys = _load_rows(storage, prefix)
    prev = _fold(kf + ev)
    if prev and len(new) < PARTIAL_FEED_RATIO * len(prev) and not forced():
        raise PartialFeedError(f"feed parcial: {len(new)} EVSE frente a {len(prev)} activos; no se escribe (si la caida es real: FORCE_KEYFRAME=1)")
    changes = diff(prev, new)
    if confirm_missing and not forced():  # forzado = el recuento nuevo es el correcto: sin espera de confirmacion
        changes = _confirm_missing(storage, source, changes)
    if changes:
        evs = mk(changes)
        if len(keys) + 1 >= MERGE_AT:  # fusionar: un solo fichero con todos los eventos del dia (put antes que delete)
            storage.put(f"{prefix}events_{ts:%H%M%S}.parquet", S.to_parquet_bytes(ev + evs, S.EVENTS))
            for k in keys:
                storage.delete(k)
        else:
            storage.put(f"{prefix}events_{ts:%H%M%S}.parquet", S.to_parquet_bytes(evs, S.EVENTS))
    return len(changes)
