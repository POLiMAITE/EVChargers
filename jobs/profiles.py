"""Perfil horario diario por fuente (para el patron semanal de la web y el estudio). python -m jobs.profiles [--days N] [--day YYYY-MM-DD]

Para cada fuente en vivo y dia UTC completo reproduce el estado en cada hora en punto y guarda los recuentos:
meta/daily_profile/source=S/date=D/profile.parquet  (hour, n, charging, available, occupied, out_of_order, unknown, operational, age_min; los ficheros antiguos no traen `operational` ni `age_min`).
Idempotente. La web lee estos ficheros pequenos en lugar de reprocesar todos los eventos.
"""
import argparse
import sys
from datetime import datetime, timedelta, timezone

import pyarrow as pa
from dotenv import load_dotenv

from core import schemas as S
from core.storage import get_storage
from jobs.build_site import CADENCE_MIN, SOURCES, ST, _day_tables, _load_runs, replay

PROFILE = pa.schema([("source", pa.string()), ("date", pa.string()), ("hour", pa.int8()), ("n", pa.int32()),
                     ("charging", pa.int32()), ("available", pa.int32()), ("occupied", pa.int32()),
                     ("out_of_order", pa.int32()), ("unknown", pa.int32()), ("operational", pa.int32()),
                     ("age_min", pa.int32())])  # minutos desde la ultima captura correcta (la hora hereda ese estado)


def profile_day(storage, src, day: datetime):
    """Una hora solo entra en el perfil si hubo una captura correcta en los `window` minutos anteriores: un corte de captura
    no debe aparecer como estado plano 'medido'. La hora 00 UTC hereda el estado final del dia anterior si existe."""
    tabs = _day_tables(storage, src, day)
    if not tabs:
        return 0
    ok_ts = sorted(r["ts_utc"] for r in _load_runs(storage, [day - timedelta(days=1), day])
                   if r["source"] == src and r["layer"] == "dynamic" and r["ok"])
    window = timedelta(minutes=max(90, 1.5 * CADENCE_MIN.get(src, 15)))
    samples = [day + timedelta(hours=h) for h in range(24)]
    _, series = replay(tabs, samples)
    rows = []
    for ts, c in series:
        n = sum(c.values())
        if n <= 0 and ts.hour == 0:
            # el keyframe del dia es posterior a 00:00:00: la hora 00 hereda el estado final de ayer (la regla de antiguedad de abajo sigue aplicando)
            ptabs = _day_tables(storage, src, day - timedelta(days=1))
            if ptabs:
                c = replay(ptabs, [ts])[1][0][1]
                n = sum(c.values())
        if n <= 0:
            continue  # hora anterior al primer keyframe
        prior = [t for t in ok_ts if ts - window <= t <= ts]
        if not prior:
            continue  # sin captura correcta reciente: celda vacia, no estado heredado
        age = int((ts - max(prior)).total_seconds() // 60)
        rows.append(dict(source=src, date=f"{day:%Y-%m-%d}", hour=ts.hour, n=n, charging=c.get(ST["CHARGING"], 0),
                         available=c.get(ST["AVAILABLE"], 0), occupied=c.get(ST["OCCUPIED"], 0) + c.get(ST["RESERVED"], 0),
                         out_of_order=c.get(ST["OUT_OF_ORDER"], 0), unknown=c.get(ST["UNKNOWN"], 0),
                         operational=c.get(ST["OPERATIONAL"], 0), age_min=age))
    if rows:
        storage.put(f"meta/daily_profile/source={src}/date={day:%Y-%m-%d}/profile.parquet", S.to_parquet_bytes(rows, PROFILE))
    return len(rows)


def main(argv=None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2, help="ultimos N dias completos (por defecto 2)")
    ap.add_argument("--day", default="")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    today = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    days = [datetime.strptime(a.day, "%Y-%m-%d").replace(tzinfo=timezone.utc)] if a.day else [today - timedelta(days=i) for i in range(1, a.days + 1)]
    storage, ok = get_storage(), True
    try:
        for src, (_, _, live, _) in SOURCES.items():
            if not live:
                continue
            for d in days:
                try:
                    print(f"[profiles] {src} {d:%Y-%m-%d}: {profile_day(storage, src, d)} horas")
                except Exception as e:
                    ok = False
                    print(f"[profiles] {src} {d:%Y-%m-%d} ERROR {type(e).__name__}: {e}")
    finally:
        storage.flush()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
