"""Datos de contexto para el estudio: precio mayorista de la electricidad y clima. python -m jobs.context

- Precio day-ahead: Energy-Charts API (Fraunhofer ISE; datos SMARD/Bundesnetzagentur, CC BY 4.0). Limite de uso: pausa entre
  zonas. No se usa Espana: la API indica uso privado/interno para esa zona (ver ESIOS en el backlog).
- Clima horario: Open-Meteo (CC BY 4.0, uso no comercial), una ciudad representativa por pais (aproximacion: el clima
  local de cada punto de carga puede diferir).
Idempotente: reescribe los ficheros por dia. Cada fuente se registra en ingestion_runs (layer=context).
"""
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

from core import http, schemas as S
from core.runlog import log_run, new_run_id
from core.storage import get_storage

ZONES = {"NL": "NL", "FI": "FI", "LT": "LT", "FR": "FR", "DE": "DE-LU", "CH": "CH"}
CITIES = {  # nombre: (pais, lat, lon)
    "NL-Amsterdam": ("NL", 52.37, 4.90), "IE-Dublin": ("IE", 53.35, -6.26), "FI-Helsinki": ("FI", 60.17, 24.94),
    "LT-Vilnius": ("LT", 54.69, 25.28), "CH-Zurich": ("CH", 47.37, 8.54), "DE-Frankfurt": ("DE", 50.11, 8.68),
    "ES-Madrid": ("ES", 40.42, -3.70), "FR-Paris": ("FR", 48.86, 2.35)}
PRICE_PAUSE_S = 6


def _json(url, params):
    import json
    for attempt in range(4):
        try:
            return json.loads(http.get(url, params=params, timeout=60).content)
        except http.HttpStatusError:
            raise
        except Exception:
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))


def _put_by_day(storage, base, key, rows, schema, tsname="ts_utc", skip_days=()):
    by = defaultdict(list)
    for r in rows:
        by[r[tsname].strftime("%Y-%m-%d")].append(r)
    for day, rs in by.items():
        if day not in skip_days:
            storage.put(f"{base}/{key}/date={day}/data.parquet", S.to_parquet_bytes(rs, schema))
    return len(by)


def prices(storage, now):
    rec_ok = True
    for cc, zone in ZONES.items():
        rec = dict(run_id=new_run_id(), ts_utc=now.replace(microsecond=0), source=f"ctx_price_{cc}", layer="context", ok=False)
        try:
            d = _json("https://api.energy-charts.info/price",
                      {"bzn": zone, "start": (now - timedelta(days=2)).strftime("%Y-%m-%d"), "end": (now + timedelta(days=1)).strftime("%Y-%m-%d")})
            ts, pr = d["unix_seconds"], d["price"]
            if not ts:
                raise ValueError("sin datos")
            step = max(1, round((ts[1] - ts[0]) / 60)) if len(ts) > 1 else 60
            rows = [dict(zone=zone, ts_utc=datetime.fromtimestamp(t, timezone.utc), price_eur_mwh=p, resolution_min=step)
                    for t, p in zip(ts, pr) if p is not None]
            _put_by_day(storage, "context/price", f"zone={zone}", rows, S.PRICE)
            rec.update(records=len(rows), ok=True)
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"[:300]
            rec_ok = False
        log_run(storage, rec)
        print(f"[price/{cc}] ok={rec['ok']} records={rec.get('records')} err={rec.get('error')}")
        time.sleep(PRICE_PAUSE_S)
    return rec_ok


def weather(storage, now):
    ok = True
    today = now.strftime("%Y-%m-%d")
    for name, (cc, lat, lon) in CITIES.items():
        rec = dict(run_id=new_run_id(), ts_utc=now.replace(microsecond=0), source=f"ctx_weather_{name}", layer="context", ok=False)
        try:
            d = _json("https://api.open-meteo.com/v1/forecast",
                      {"latitude": lat, "longitude": lon, "hourly": "temperature_2m,precipitation,wind_speed_10m",
                       "past_days": 2, "forecast_days": 1, "timezone": "UTC"})["hourly"]
            rows = [dict(location=name, country=cc, ts_utc=datetime.fromisoformat(t).replace(tzinfo=timezone.utc),
                         temp_c=a, precip_mm=b, wind_kmh=c)
                    for t, a, b, c in zip(d["time"], d["temperature_2m"], d["precipitation"], d["wind_speed_10m"])]
            _put_by_day(storage, "context/weather", f"location={name}", rows, S.WEATHER, skip_days=(today,))  # hoy = prevision
            rec.update(records=len(rows), ok=True)
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"[:300]
            ok = False
        log_run(storage, rec)
        print(f"[weather/{name}] ok={rec['ok']} records={rec.get('records')} err={rec.get('error')}")
        time.sleep(1)
    return ok


def main() -> int:
    load_dotenv()
    storage = get_storage()
    now = datetime.now(timezone.utc)
    try:
        a, b = prices(storage, now), weather(storage, now)
    finally:
        storage.flush()
    return 0 if a and b else 1


if __name__ == "__main__":
    sys.exit(main())
