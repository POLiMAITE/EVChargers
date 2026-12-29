"""Punto de entrada: python -m jobs.run {dynamic|static|tariffs|compact} [--sources ch_ichtanke,es_nap]

Cada fuente se ejecuta aislada: un fallo se registra en ingestion_runs y el resto sigue.
Codigo de salida: 0 si todas las fuentes fueron bien; 1 si alguna fallo (asi GitHub avisa por email aunque las demas
hayan guardado sus datos).
"""
import argparse
import hashlib
import json
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

from connectors.ch_ichtanke.connector import ChIchTankeStrom
from connectors.dk_spirii.connector import DkSpirii
from connectors.de_bnetza.connector import DeBnetza
from connectors.de_mobidata.connector import DeMobidata
from connectors.at_econtrol.connector import AtEControl
from connectors.es_nap.connector import EsNap
from connectors.es_reve.connector import EsReve
from connectors.fi_digitraffic.connector import FiDigitraffic
from connectors.fr_irve.connector import FrIrve
from connectors.ie_tii.connector import IeTii
from connectors.kr_ev.connector import KrEv
from connectors.lt_vialietuva.connector import LtViaLietuva
from connectors.lu_chargy.connector import LuChargy
from connectors.nl_ndw.connector import NlNdw
from connectors.nobil.connector import NoNobil, SeNobil
from connectors.pl_eipa.connector import PlEipa
from connectors.pt_mobie.connector import PtMobie
from connectors.uk_ocpi.connector import UkOcpi
from connectors.uk_ubitricity.connector import UkUbitricity
from core import cdc, http, schemas as S
from core.clean import clean_static
from core.redact import sanitize_text
from core.runlog import log_run, new_run_id
from core.storage import get_storage

REGISTRY = {c.name: c for c in (ChIchTankeStrom(), NlNdw(), IeTii(), FiDigitraffic(), LtViaLietuva(), DeMobidata(), EsNap(), EsReve(), FrIrve(), NoNobil(), SeNobil(), KrEv(), UkOcpi(), DeBnetza(), LuChargy(), AtEControl(), PlEipa(), UkUbitricity(), PtMobie(), DkSpirii())}
NON_OPERATIONAL = {"REMOVED", "PLANNED", "EvseNotFound"}


def _cooldown_key(name): return f"state/cooldown_{name}.json"


def check_cooldown(storage, name, now=None):
    """Tras un 429 la API pide esperar al inicio de la hora siguiente: ninguna ejecucion posterior (cron, a mano o
    reintento) vuelve a gastar cuota hasta entonces. El estado vive en storage (en la nube cada ejecucion es efimera)."""
    raw = storage.get(_cooldown_key(name))
    now = now or datetime.now(timezone.utc)
    if raw:
        until = datetime.fromisoformat(json.loads(raw)["until"])
        if now < until:
            raise http.RateLimitExceeded(f"{name}: en espera por un 429 anterior hasta {until:%H:%M} UTC")


def set_cooldown(storage, name, now=None):
    now = now or datetime.now(timezone.utc)
    until = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1, minutes=1)
    storage.put(_cooldown_key(name), json.dumps({"until": until.isoformat()}).encode())


def _stats(rows_or_map, layer):
    """Devuelve (n, % nulos, % desconocido). En dinamico, los retirados/planificados no cuentan como 'desconocido'."""
    if layer == "dynamic":
        vals = list(rows_or_map.values())
        n = len(vals) or 1
        unk = sum(1 for v in vals if v[0] == 0 and v[1] not in NON_OPERATIONAL)
        return len(vals), 0.0, 100 * unk / n
    n = len(rows_or_map) or 1
    cols = ("lat", "lon", "operator", "max_power_kw") if layer == "static" else ("price_energy_kwh", "currency")
    nulls = sum(1 for r in rows_or_map for c in cols if r.get(c) is None)
    return len(rows_or_map), 100 * nulls / (n * len(cols)), 0.0


def _hash_rows(rows, layer):
    """Hash independiente del orden de las filas (un feed que reordena no genera capturas redundantes)."""
    key = "evse_id" if layer == "static" else "tariff_id"
    h = hashlib.sha256()
    for r in sorted(rows, key=lambda r: str(r.get(key))):
        h.update(repr(sorted((k, v) for k, v in r.items() if k != "capture_date")).encode())
    return h.hexdigest()


def run_layer(storage, conn, layer):
    rec = dict(run_id=new_run_id(), ts_utc=datetime.now(timezone.utc).replace(microsecond=0),
               source=conn.name, layer=layer, ok=False)
    try:
        if conn.cooldown_on_429:
            check_cooldown(storage, conn.name)
        if conn.max_requests_per_hour:
            http.check_budget(storage, conn.name, conn.max_requests_per_hour, layer if conn.budget_per_layer else None)
        conn.storage = storage
        f = getattr(conn, f"fetch_{layer}")()
        ts = datetime.now(timezone.utc).replace(microsecond=0)  # instante de la captura (tras la descarga)
        rec.update(ts_utc=ts, latency_ms=f.latency_ms, http_status=f.http_status, bytes_downloaded=f.bytes_downloaded)
        data = f.data
        if layer == "static":
            data, rec["n_dups"], rec["n_invalid"] = clean_static(data)
        n, pct_null, pct_unknown = _stats(data, layer)
        rec.update(records=n, pct_null=pct_null, pct_unknown=pct_unknown)
        if n == 0:
            raise ValueError("respuesta vacia")
        if layer == "dynamic":
            rec["events_written"] = cdc.write_cycle(storage, conn.name, conn.country, data, rec["run_id"], ts,
                                                     # un barrido de solo cambios hereda el resto: no dice nada sobre los ausentes (borraria los pendientes de confirmar)
                                                     confirm_missing=conn.confirm_missing and not f.notes.get("delta"))
        else:
            hkey, ckey, h = f"state/{layer}_hash_{conn.name}.txt", f"state/{layer}_count_{conn.name}.txt", _hash_rows(data, layer)
            old, prev = storage.get(hkey), storage.get(ckey)
            if old is None or old.decode() != h:
                # un catalogo truncado (pagina fallida, feed parcial) no debe sustituir al bueno: mismo criterio que el CDC (50 %)
                forced = os.getenv("FORCE_STATIC") == "1" or os.getenv("FORCE_KEYFRAME") == "1"
                if prev and not forced and n < cdc.PARTIAL_FEED_RATIO * int(prev):
                    raise cdc.PartialFeedError(f"catalogo {layer} parcial: {n} frente a {int(prev)}; no se escribe (si el cambio es real: FORCE_KEYFRAME=1)")
                storage.put(ckey, str(n).encode())
                schema = S.STATIC if layer == "static" else S.TARIFFS
                storage.put(f"{layer}/source={conn.name}/capture_date={ts:%Y-%m-%d}/{layer}.parquet",
                            S.to_parquet_bytes(data, schema))
                storage.put(hkey, h.encode())
                rec["events_written"] = n
            else:
                if prev is None:
                    storage.put(ckey, str(n).encode())  # siembra el recuento de referencia (capturas anteriores a la guarda)
                rec["events_written"] = 0
        for k, v in f.state.items():
            storage.put(k, v)
        rec["ok"] = True
        if f.notes.get("warning"):  # exito parcial (p. ej. un feed de uk_ocpi caido): queda en ingestion_runs.error sin poner la ejecucion en rojo
            rec["error"] = str(f.notes["warning"])[:500]
            print(f"[{conn.name}/{layer}] AVISO: {rec['error']}")
    except Exception as e:  # aislamiento de fallos
        rec["error"] = sanitize_text(f"{type(e).__name__}: {e}")[:500]
        code = getattr(e, "status", None) or getattr(getattr(e, "response", None), "status_code", None)
        if code:
            rec["http_status"] = code
        if code == 429 and conn.cooldown_on_429 and not isinstance(e, http.RateLimitExceeded):
            set_cooldown(storage, conn.name)
        print(sanitize_text(traceback.format_exc()), file=sys.stderr, end="")
    log_run(storage, rec)
    print(f"[{conn.name}/{layer}] ok={rec['ok']} records={rec.get('records')} events={rec.get('events_written')} "
          f"latency={rec.get('latency_ms')}ms dups={rec.get('n_dups')} invalid={rec.get('n_invalid')} err={rec.get('error')}")
    return rec["ok"]


def main(argv=None):
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("layer", choices=["dynamic", "static", "tariffs", "compact"])
    ap.add_argument("--sources", default="")
    ap.add_argument("--if-missing", action="store_true", help="solo capas estaticas/tarifas: omite las fuentes que ya tienen alguna captura guardada")
    a = ap.parse_args(argv)
    storage = get_storage()
    if a.layer == "compact":
        from jobs.compact import compact_previous_day
        compact_previous_day(storage)
        return 0
    wanted = [s for s in a.sources.split(",") if s] or [n for n, c in REGISTRY.items() if not c.slow]
    unknown = [s for s in wanted if s not in REGISTRY]
    if unknown:
        print(f"[run] fuentes desconocidas: {unknown}; disponibles: {list(REGISTRY)}")
        return 2
    results = []
    try:
        todo = [s for s in wanted if a.layer in REGISTRY[s].layers]
        if a.if_missing:
            have = [s for s in todo if storage.list(f"{a.layer}/source={s}/")]
            for s in have:
                print(f"[run] {s}/{a.layer}: ya hay capturas, se omite (--if-missing)")
            todo = [s for s in todo if s not in have]
        results = [run_layer(storage, REGISTRY[s], a.layer) for s in todo]
    finally:
        storage.flush()  # almacenes por lotes (Hugging Face): un solo commit por ejecucion, aunque algo falle
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
