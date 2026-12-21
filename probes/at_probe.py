"""Sonda de E-Control Austria (Ladestellenverzeichnis). Se ejecuta SOLO en Actions (workflow `probe-at`), donde vive AT_ECONTROL_API_KEY.

Convencion confirmada por el propietario (documentacion de la cuenta): cabecera `Apikey: <clave>` y cabecera `Referer` obligatoria (la web registrada).
Hace como maximo 14 peticiones, con pausa: GET /countries/AT/operators y la especificacion OpenAPI. Escribe SOLO la forma de las respuestas (codigo, tipo,
tamano, claves, nombres de rutas/parametros); nunca la clave ni cabeceras de peticion. Uso: AT_ECONTROL_API_KEY=... [AT_REFERER=...] python probes/at_probe.py
"""
import os
import re
import sys
import time

import httpx

BASE = "https://api.e-control.at/charge/1.0"
UA = "ev-charging-research-probe/0.1 (academic study)"
DEFAULT_REFERER = "https://polimaite.github.io/EVChargers/"


def _mask(text: str, key: str) -> str:
    return text.replace(key, "***")


def _shape(d, depth=0):
    if isinstance(d, dict):
        return "{" + ", ".join(f"{k}: {_shape(v, depth + 1) if depth < 2 else '…'}" for k, v in list(d.items())[:14]) + "}"
    if isinstance(d, list):
        return f"[{len(d)} x {_shape(d[0], depth + 1) if d else '∅'}]"
    return type(d).__name__


def main() -> int:
    key = os.getenv("AT_ECONTROL_API_KEY", "").strip()
    if not key:
        print("[at_probe] falta AT_ECONTROL_API_KEY")
        return 1
    referer = os.getenv("AT_REFERER", "").strip() or DEFAULT_REFERER
    print(f"[at_probe] Referer usado: {referer}")
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/json", "Apikey": key, "Referer": referer}) as c:
        r = c.get(BASE + "/countries/AT/operators")
        print(f"[at_probe] /countries/AT/operators: HTTP {r.status_code} ({len(r.content)} bytes, {r.headers.get('content-type', '')[:40]})")
        if r.status_code != 200:
            print("[at_probe] cuerpo:", _mask(r.text[:200], key))
            return 3
        try:
            d = r.json()
        except ValueError:
            print("[at_probe] no es JSON:", _mask(r.text[:200], key))
            return 2
        print("[at_probe] forma:", _shape(d))
        for h in ("x-total-count", "link", "x-ratelimit-limit", "x-ratelimit-remaining", "retry-after"):
            if h in r.headers:
                print(f"[at_probe] cabecera {h}: {r.headers[h][:100]}")
        # /search existe (400 "latitude parameter is missing"): se descubren los parametros obligatorios por sus mensajes de error (max. 8 peticiones)
        defaults = {"latitude": "47.6", "longitude": "14.1", "distance": "300", "radius": "300", "maxDistance": "300", "limit": "5", "size": "5", "page": "0"}
        params: dict = {}
        for _ in range(8):
            time.sleep(3)
            r = c.get(BASE + "/search", params=params, timeout=120)
            print(f"[at_probe] /search {sorted(params)}: HTTP {r.status_code} ({len(r.content)} bytes, {r.headers.get('content-type', '')[:40]})")
            if r.status_code == 200:
                for h in ("x-total-count", "link", "x-ratelimit-limit", "x-ratelimit-remaining"):
                    if h in r.headers:
                        print(f"[at_probe]   cabecera {h}: {r.headers[h][:100]}")
                try:
                    print("[at_probe]   forma:", _shape(r.json())[:900])
                except ValueError:
                    print("[at_probe]   no JSON:", _mask(r.text[:120], key))
                break
            msg = _mask(r.text[:300], key).replace("\n", " ")
            print("[at_probe]   cuerpo:", msg)
            m = re.search(r"(\w+) parameter is missing", msg)
            if not m or m.group(1) not in defaults:
                break
            params[m.group(1)] = defaults[m.group(1)]
        for path in ("/v3/api-docs/public-api", "/v3/api-docs"):
            time.sleep(2)
            r = c.get(BASE + path)
            print(f"[at_probe] {path}: HTTP {r.status_code} ({len(r.content)} bytes)")
            if r.status_code == 200:
                try:
                    o = r.json()
                except ValueError:
                    continue
                print("[at_probe] info:", o.get("info", {}).get("title"), o.get("info", {}).get("version"))
                for p, ops in sorted(o.get("paths", {}).items()):
                    for m, op in ops.items():
                        print(f"[at_probe] {m.upper():6} {p}  ({','.join(x.get('name', '?') for x in op.get('parameters', []))})")
                print("[at_probe] esquemas:", ", ".join(sorted((o.get("components") or {}).get("schemas", {}))[:60]))
                break
    return 0


if __name__ == "__main__":
    sys.exit(main())
