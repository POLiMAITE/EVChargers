"""Salud de la captura: capturas correctas por fuente en las últimas 24 h, antigüedad de la última y último error.

    .venv/Scripts/python -X utf8 -m tools.health            (desde la raíz del repo; usa .env: SOLO LEE el dataset real)

Equivale a mirar `meta/ingestion_runs` a mano. Las fuentes de 15 min deberían rondar 80-96 capturas/día; REVE ~48 (2 barridos/h);
Alemania 8. Es lo primero que hay que mirar cuando algo parece raro.
"""
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from jobs.build_site import _read_many  # noqa: E402
from core.storage import get_storage  # noqa: E402

ESPERADAS = {"uk_ocpi": 48, "nl_ndw": 96, "ie_tii": 96, "fi_digitraffic": 96, "lt_vialietuva": 96, "ch_ichtanke": 96, "de_mobidata": 8, "es_reve": 48, "at_econtrol": 48, "pl_eipa": 48, "pt_mobie": 48, "dk_spirii": 48, "lu_chargy": 96, "fr_irve": 96}


def main(horas: int = 24):
    st, now = get_storage(read_only=True), datetime.now(timezone.utc)
    dias = {(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(2)}
    claves = [k for d in sorted(dias) for k in st.list(f"meta/ingestion_runs/date={d}/") if k.endswith(".parquet")]
    filas = [r for t in _read_many(st, claves) for r in t.to_pylist()]  # descarga en paralelo (HF: una peticion por fichero)
    por = defaultdict(lambda: dict(ok=0, n=0, ultima=None, error="", avisos=0, aviso=""))
    for r in filas:
        t = r["ts_utc"] if r["ts_utc"].tzinfo else r["ts_utc"].replace(tzinfo=timezone.utc)
        if now - t > timedelta(hours=horas) or r["layer"] != "dynamic":
            continue
        d = por[r["source"]]
        d["n"] += 1
        d["ok"] += bool(r["ok"])
        if r["ok"] and (d["ultima"] is None or t > d["ultima"]):
            d["ultima"] = t
        if not r["ok"]:
            d["error"] = f"{r['http_status'] or '-'} {(r['error'] or '')[:80]}"
        elif r.get("error"):  # exito parcial (p. ej. un feed de uk_ocpi caido): no pone nada en rojo, solo queda aqui y en ingestion_runs.error
            d["avisos"] += 1
            d["aviso"] = r["error"][:110]
    print(f"Capturas dinámicas de las últimas {horas} h (ahora: {now:%Y-%m-%d %H:%M} UTC)\n")
    for src, d in sorted(por.items()):
        esp = ESPERADAS.get(src)
        edad = "—" if d["ultima"] is None else f"hace {int((now - d['ultima']).total_seconds() / 60)} min"
        print(f"{src:16} {d['ok']:3}/{d['n']:<3} correctas" + (f" (esperadas ~{esp})" if esp else "") + f"  última correcta {edad}" + (f"  | último error: {d['error']}" if d["error"] else "") + (f"  | {d['avisos']} aviso(s) de éxito parcial, último: {d['aviso']}" if d["avisos"] else ""))


if __name__ == "__main__":
    main()
