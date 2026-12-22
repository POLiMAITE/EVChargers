"""Sonda de EIPA / UDT (Polonia). Se ejecuta SOLO en Actions (workflow `probe-pl`), donde vive PL_EIPA_TOKEN.

Comprueba si PL_EIPA_TOKEN es una clave de exportacion de lector (https://eipa.udt.gov.pl/reader/docs): pide `dynamic` y `point` (2 peticiones; el acceso
tiene un limite de descargas por hora). La clave va EN LA RUTA, asi que nunca se imprime una URL ni el texto de una excepcion. Solo se escriben recuentos.
Uso: PL_EIPA_TOKEN=... python probes/pl_probe.py
"""
import os
import sys
import time
from collections import Counter

import httpx

BASE = "https://eipa.udt.gov.pl/reader/export-data/"
UA = "ev-charging-research-probe/0.1 (academic study)"


def _keys(rows):
    out = Counter()
    for r in rows[:200]:
        if isinstance(r, dict):
            out.update(r.keys())
    return ", ".join(sorted(out))


def shape(x, path, out, depth=0):
    """Rutas de claves -> tipos (nunca valores)."""
    if isinstance(x, dict) and depth < 4:
        for k, v in x.items():
            shape(v, f"{path}.{k}" if path else k, out, depth + 1)
    elif isinstance(x, list) and depth < 4:
        for v in x[:3]:
            shape(v, path + "[]", out, depth + 1)
    else:
        out.setdefault(path, set()).add(type(x).__name__)


def main() -> int:
    key = os.getenv("PL_EIPA_TOKEN", "").strip()
    if not key:
        print("[pl_probe] falta PL_EIPA_TOKEN")
        return 1
    ids = set()
    with httpx.Client(timeout=180, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/json"}) as c:
        for resource in ("station", "pool", "operator"):
            try:
                r = c.get(f"{BASE}{resource}/{key}")
            except httpx.HTTPError as e:
                print(f"[pl_probe] {resource}: error de red {type(e).__name__}")
                return 2
            print(f"[pl_probe] {resource}: HTTP {r.status_code} ({len(r.content)} bytes, {r.headers.get('content-type', '')[:40]})")
            if r.status_code != 200:
                return 3
            try:
                d = r.json()
            except ValueError:
                print("[pl_probe]   no es JSON (probablemente la clave no es de exportacion)")
                return 4
            rows = d.get("data") if isinstance(d, dict) else d
            if not isinstance(rows, list):
                print("[pl_probe]   forma inesperada; claves:", ", ".join(sorted(d))[:200] if isinstance(d, dict) else type(d).__name__)
                return 4
            print(f"[pl_probe]   generated={d.get('generated') if isinstance(d, dict) else None} | registros={len(rows)} | campos: {_keys(rows)}")
            out: dict = {}
            for row in rows[:500]:
                shape(row, "", out)
            for k, t in sorted(out.items()):
                print(f"[pl_probe]   {k}: {sorted(t)}")
            if resource != "point":
                time.sleep(3)
                continue
            if resource == "dynamic":
                ids = {x.get("point_id") or x.get("id") for x in rows if isinstance(x, dict)}
                st = [x.get("status") for x in rows if isinstance(x, dict) and isinstance(x.get("status"), dict)]
                print("[pl_probe]   con estado:", len(st), "| claves de status:", _keys(st))
                print("[pl_probe]   (availability, status):", Counter((s.get("availability"), s.get("status")) for s in st).most_common(8))
                days = Counter(str(s.get("ts", ""))[:10] for s in st)
                print("[pl_probe]   fechas de ts mas frecuentes:", days.most_common(5))
            else:
                print("[pl_probe]   ids de 'dynamic' presentes en 'point':", sum(1 for x in rows if isinstance(x, dict) and x.get("id") in ids), "de", len(ids))
            time.sleep(3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
