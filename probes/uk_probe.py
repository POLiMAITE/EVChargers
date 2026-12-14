"""Sonda del agregador del Reino Unido. Pide POCO: una pagina de 100 ubicaciones por feed activo (char.gy bloqueo a esta IP con ~8 peticiones
seguidas), muestra X-Total-Count, los estados OCPI vistos (para verificar mapping.yaml) y la lista de feeds pendientes de solicitud.

Uso:   .venv/Scripts/python -X utf8 probes/uk_probe.py
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
from connectors.uk_ocpi.connector import _headers, load_feeds  # noqa: E402
from core.http import UA  # noqa: E402


def main():
    feeds = load_feeds()
    for f in feeds:
        if not (f.get("enabled") and f.get("url")):
            continue
        print(f"\n=== {f['name']} ({f['id']}) ===")
        try:
            h = {"User-Agent": UA, "Accept": "application/json", **_headers(f)}
        except RuntimeError as e:
            print("  ", e); continue
        t = time.time()
        params = {"offset": 0, "limit": 100} if f.get("paginate", True) else None
        r = httpx.get(f["url"], headers=h, params=params, timeout=60)
        print(f"  HTTP {r.status_code}, {len(r.content)} bytes, {time.time() - t:.1f} s, X-Total-Count={r.headers.get('x-total-count')}")
        if r.status_code != 200:
            print("  ", r.text[:200]); continue
        doc = r.json()
        data = doc.get("data", []) if isinstance(doc, dict) else doc
        print("  ubicaciones en la pagina:", len(data))
        st = Counter(e.get("status") for loc in data for e in loc.get("evses", []))
        print("  estados OCPI vistos (revisar mapping.yaml):", dict(st))
        if data:
            print("  campos de la primera ubicacion:", ", ".join(data[0]))
    print("\nFeeds pendientes de solicitud (ver docs/UK_OPERATORS.md):")
    for f in feeds:
        if not f.get("enabled"):
            print(f"  - {f['name']}: {f.get('request') or f.get('url') or 'sin pagina publica'}")


if __name__ == "__main__":
    main()
