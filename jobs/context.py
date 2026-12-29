"""Datos de contexto para el estudio: precio mayorista de la electricidad y clima. python -m jobs.context

- Precio day-ahead: Energy-Charts API (Fraunhofer ISE; datos SMARD/Bundesnetzagentur, CC BY 4.0). Limite de uso: pausa entre
  zonas. No se usa Espana: la API indica uso privado/interno para esa zona (ver ESIOS en el backlog).
- Clima horario: Open-Meteo (CC BY 4.0, uso no comercial), una ciudad representativa por pais (aproximacion: el clima
  local de cada punto de carga puede diferir).

Cada ejecucion pide desde el primer dia incompleto de los ultimos LOOKBACK_DAYS (2 dias si no falta nada), asi que un fallo de varios dias se
recupera solo. Los dias se FUSIONAN con lo ya guardado: una respuesta que solo trae parte de un dia nunca borra el resto (2026-12-29).
Cada bloque tiene un tope de tiempo y se confirma por separado. Cada fuente se registra en ingestion_runs (layer=context).
"""
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

from core import http, schemas as S
from core.redact import sanitize_text
from core.runlog import log_run, new_run_id
from core.storage import get_storage

ZONES = {"NL": "NL", "FI": "FI", "LT": "LT", "FR": "FR", "DE": "DE-LU", "CH": "CH"}
CITIES = {  # nombre: (pais, lat, lon)
    "NL-Amsterdam": ("NL", 52.37, 4.90), "IE-Dublin": ("IE", 53.35, -6.26), "FI-Helsinki": ("FI", 60.17, 24.94),
    "LT-Vilnius": ("LT", 54.69, 25.28), "CH-Zurich": ("CH", 47.37, 8.54), "DE-Frankfurt": ("DE", 50.11, 8.68),
    "ES-Madrid": ("ES", 40.42, -3.70), "FR-Paris": ("FR", 48.86, 2.35)}
PRICE_PAUSE_S = 6
ATTEMPTS = 3
TIMEOUT_S = 45
BUDGET_S = 12 * 60   # por bloque (clima, precios): el trabajo diario tiene 60 min y el 2026-12-29 se quedo 55 aqui
LOOKBACK_DAYS = 30
RECENT_DAYS = 2      # se reescriben siempre: la fuente puede corregirlos
DAYS_KEY = "state/context_days.json"  # serie -> dias ya completos (evita releer cada dia los ficheros antiguos)


def _json(url, params, deadline):
    for attempt in range(ATTEMPTS):
        if time.monotonic() > deadline:
            raise TimeoutError("agotado el tiempo reservado a este bloque; se recupera en la proxima ejecucion")
        try:  # retries=1: los reintentos son los de este bucle (antes se multiplicaban con los de core.http)
            return json.loads(http.get(url, params=params, timeout=TIMEOUT_S, retries=1).content)
        except http.HttpStatusError:
            raise
        except Exception:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(10 * (attempt + 1))


def _day(ts) -> str:
    return ts.strftime("%Y-%m-%d")


def _complete(rows) -> bool:
    """El dia UTC entero esta cubierto (24 horas; los precios pueden venir cada 15, 30 o 60 min)."""
    return sum(r.get("resolution_min") or 60 for r in rows) >= 24 * 60


def _first_pending(storage, base, key, done, now):
    """Primer dia que hay que pedir: el primero incompleto de los ultimos LOOKBACK_DAYS, sin ir antes del inicio de la serie."""
    recent = now - timedelta(days=RECENT_DAYS)
    have = {k.split("date=")[1].split("/")[0] for k in storage.list(f"{base}/{key}/")}
    if not have:
        return recent
    d = max(now - timedelta(days=LOOKBACK_DAYS), datetime.strptime(min(have), "%Y-%m-%d").replace(tzinfo=timezone.utc))
    while _day(d) < _day(recent):
        day = _day(d)
        if day not in done:
            if day not in have or not _complete(S.read_parquet_bytes(storage.get(f"{base}/{key}/date={day}/data.parquet"))):
                return d
            done.add(day)
        d += timedelta(days=1)
    return recent


def _put_by_day(storage, base, key, rows, schema, done, first, now, skip_days=()):
    """Guarda las filas por dia UTC fusionandolas con las existentes (gana la nueva). Los dias completos y ya no recientes no se tocan."""
    by = defaultdict(dict)
    for r in rows:
        by[_day(r["ts_utc"])][r["ts_utc"]] = r
    for day, new in by.items():
        if day in skip_days or (day in done and day < _day(now - timedelta(days=RECENT_DAYS))):
            continue
        path = f"{base}/{key}/date={day}/data.parquet"
        raw = storage.get(path)
        if raw is None and day < _day(first):
            continue  # la API empieza a medianoche local: un resto del dia anterior a lo pedido no abre un fichero incompleto
        merged = {r["ts_utc"]: r for r in S.read_parquet_bytes(raw)} if raw else {}
        merged.update(new)
        full = [merged[t] for t in sorted(merged)]
        storage.put(path, S.to_parquet_bytes(full, schema))
        if day < _day(now) and _complete(full):
            done.add(day)
    return len(by)


def _collect(storage, now, items, fetch, base, schema, pause, skip_days=()):
    """Bucle comun: items = [(nombre en ingestion_runs, clave de la particion, datos para fetch)]."""
    ok, deadline = True, time.monotonic() + BUDGET_S
    raw = storage.get(DAYS_KEY)
    state = json.loads(raw) if raw else {}
    oldest = _day(now - timedelta(days=LOOKBACK_DAYS + 1))
    for name, key, item in items:
        rec = dict(run_id=new_run_id(), ts_utc=now.replace(microsecond=0), source=name, layer="context", ok=False)
        done = set(state.get(f"{base}/{key}", ()))
        try:
            first = _first_pending(storage, base, key, done, now)
            rows = fetch(item, first, deadline)
            if not rows:
                raise ValueError("sin datos")
            _put_by_day(storage, base, key, rows, schema, done, first, now, skip_days)
            rec.update(records=len(rows), ok=True)
        except Exception as e:
            rec["error"] = sanitize_text(f"{type(e).__name__}: {e}")[:300]
            ok = False
        state[f"{base}/{key}"] = sorted(d for d in done if d >= oldest)
        log_run(storage, rec)
        print(f"[{name}] ok={rec['ok']} records={rec.get('records')} err={rec.get('error')}", flush=True)
        time.sleep(pause)
    storage.put(DAYS_KEY, json.dumps(state, sort_keys=True).encode())
    return ok


def prices(storage, now):
    def fetch(zone, first, deadline):
        d = _json("https://api.energy-charts.info/price",
                  {"bzn": zone, "start": _day(first), "end": _day(now + timedelta(days=1))}, deadline)
        ts, pr = d["unix_seconds"], d["price"]
        step = max(1, round((ts[1] - ts[0]) / 60)) if len(ts) > 1 else 60
        return [dict(zone=zone, ts_utc=datetime.fromtimestamp(t, timezone.utc), price_eur_mwh=p, resolution_min=step)
                for t, p in zip(ts, pr) if p is not None]
    return _collect(storage, now, [(f"ctx_price_{cc}", f"zone={z}", z) for cc, z in ZONES.items()], fetch,
                    "context/price", S.PRICE, PRICE_PAUSE_S)


def weather(storage, now):
    def fetch(name, first, deadline):
        cc, lat, lon = CITIES[name]
        d = _json("https://api.open-meteo.com/v1/forecast",
                  {"latitude": lat, "longitude": lon, "hourly": "temperature_2m,precipitation,wind_speed_10m",
                   "past_days": (now.date() - first.date()).days, "forecast_days": 1, "timezone": "UTC"}, deadline)["hourly"]
        return [dict(location=name, country=cc, ts_utc=datetime.fromisoformat(t).replace(tzinfo=timezone.utc),
                     temp_c=a, precip_mm=b, wind_kmh=c)
                for t, a, b, c in zip(d["time"], d["temperature_2m"], d["precipitation"], d["wind_speed_10m"])]
    return _collect(storage, now, [(f"ctx_weather_{n}", f"location={n}", n) for n in CITIES], fetch,
                    "context/weather", S.WEATHER, 1, skip_days=(_day(now),))  # hoy = prevision


def main() -> int:
    load_dotenv()
    storage = get_storage()
    now = datetime.now(timezone.utc)
    ok = True
    for block in (weather, prices):  # primero el clima: la API de precios es la que mas falla
        try:
            ok = block(storage, now) and ok
        finally:
            storage.flush()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
