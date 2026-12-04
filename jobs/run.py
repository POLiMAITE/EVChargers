"""Punto de entrada: python -m jobs.run {dynamic|static|tariffs|compact} [--sources ch_ichtanke,es_nap]

Cada fuente se ejecuta aislada: un fallo se registra en ingestion_runs y el resto sigue.
"""
import argparse
import hashlib
import sys
import traceback
from datetime import datetime, timezone

from dotenv import load_dotenv

from connectors.ch_ichtanke.connector import ChIchTankeStrom
from connectors.es_nap.connector import EsNap
from connectors.fr_irve.connector import FrIrve
from connectors.ie_tii.connector import IeTii
from connectors.nl_ndw.connector import NlNdw
from core import cdc, http, schemas as S
from core.runlog import log_run, new_run_id
from core.storage import get_storage

REGISTRY = {c.name: c for c in (ChIchTankeStrom(), NlNdw(), IeTii(), EsNap(), FrIrve())}


def _stats(rows_or_map, layer):
    if layer == "dynamic":
        vals = list(rows_or_map.values())
        n = len(vals) or 1
        return len(vals), 0.0, 100 * sum(1 for v in vals if v[0] == 0) / n
    n = len(rows_or_map) or 1
    cols = ("lat", "lon", "operator", "max_power_kw") if layer == "static" else ("price_energy_kwh", "currency")
    nulls = sum(1 for r in rows_or_map for c in cols if r.get(c) is None)
    return len(rows_or_map), 100 * nulls / (n * len(cols)), 0.0


def _hash_rows(rows):
    h = hashlib.sha256()
    for r in rows:
        h.update(repr(sorted((k, v) for k, v in r.items() if k != "capture_date")).encode())
    return h.hexdigest()


def run_layer(storage, conn, layer):
    ts = datetime.now(timezone.utc).replace(microsecond=0)
    rec = dict(run_id=new_run_id(), ts_utc=ts, source=conn.name, layer=layer, ok=False)
    try:
        if conn.max_requests_per_hour:
            http.check_budget(storage, conn.name, conn.max_requests_per_hour)
        f = getattr(conn, f"fetch_{layer}")()
        rec.update(latency_ms=f.latency_ms, http_status=f.http_status, bytes_downloaded=f.bytes_downloaded)
        n, pct_null, pct_unknown = _stats(f.data, layer)
        rec.update(records=n, pct_null=pct_null, pct_unknown=pct_unknown)
        if n == 0:
            raise ValueError("respuesta vacia")
        if layer == "dynamic":
            rec["events_written"] = cdc.write_cycle(storage, conn.name, conn.country, f.data, rec["run_id"], ts)
        else:
            hkey, h = f"state/{layer}_hash_{conn.name}.txt", _hash_rows(f.data)
            old = storage.get(hkey)
            if old is None or old.decode() != h:
                schema = S.STATIC if layer == "static" else S.TARIFFS
                storage.put(f"{layer}/source={conn.name}/capture_date={ts:%Y-%m-%d}/{layer}.parquet",
                            S.to_parquet_bytes(f.data, schema))
                storage.put(hkey, h.encode())
                rec["events_written"] = n
            else:
                rec["events_written"] = 0
        rec["ok"] = True
    except Exception as e:  # aislamiento de fallos
        rec["error"] = f"{type(e).__name__}: {e}"[:500]
        traceback.print_exc()
    log_run(storage, rec)
    print(f"[{conn.name}/{layer}] ok={rec['ok']} records={rec.get('records')} events={rec.get('events_written')} "
          f"latency={rec.get('latency_ms')}ms err={rec.get('error')}")
    return rec["ok"]


def main(argv=None):
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("layer", choices=["dynamic", "static", "tariffs", "compact"])
    ap.add_argument("--sources", default="")
    a = ap.parse_args(argv)
    storage = get_storage()
    if a.layer == "compact":
        from jobs.compact import compact_previous_day
        compact_previous_day(storage)
        return 0
    wanted = [s for s in a.sources.split(",") if s] or list(REGISTRY)
    results = [run_layer(storage, REGISTRY[s], a.layer) for s in wanted
               if a.layer in REGISTRY[s].layers]
    storage.flush()  # almacenes por lotes (Hugging Face): un solo commit por ejecucion
    return 0 if (not results or any(results)) else 1  # falla el job solo si TODAS las fuentes fallan


if __name__ == "__main__":
    sys.exit(main())
