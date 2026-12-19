"""Sonda de E-Control Austria (Ladestellenverzeichnis). Se ejecuta SOLO en Actions (workflow `probe-at`), donde vive AT_ECONTROL_API_KEY.

Hace como mucho 5 peticiones (una por convencion de cabecera de clave, con pausa) a la especificacion OpenAPI publica de la API
(`/charge/1.0/v3/api-docs/public-api`) y escribe SOLO la forma de la API: rutas, metodos y nombres de parametros. Nunca imprime la clave
ni cabeceras de peticion. Uso: AT_ECONTROL_API_KEY=... python probes/at_probe.py
"""
import json
import os
import sys
import time

import httpx

BASE = "https://api.e-control.at/charge/1.0"
DOCS = BASE + "/v3/api-docs/public-api"
UA = "ev-charging-research-probe/0.1 (academic study)"


def main() -> int:
    key = os.getenv("AT_ECONTROL_API_KEY", "").strip()
    if not key:
        print("[at_probe] falta AT_ECONTROL_API_KEY")
        return 1
    conv = [("x-api-key", {"x-api-key": key}, None), ("api-key", {"api-key": key}, None), ("apikey", {"apikey": key}, None),
            ("Authorization: Bearer", {"Authorization": f"Bearer {key}"}, None), ("query apiKey", {}, {"apiKey": key})]
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/json"}) as c:
        for name, headers, params in conv:
            r = c.get(DOCS, headers=headers, params=params)
            print(f"[at_probe] convencion '{name}': HTTP {r.status_code} ({len(r.content)} bytes, {r.headers.get('content-type', '')[:40]})")
            if r.status_code == 200:
                try:
                    d = r.json()
                except ValueError:
                    print("[at_probe] 200 pero no es JSON:", r.text[:200].replace(key, "***"))
                    return 2
                print("[at_probe] info:", d.get("info", {}).get("title"), d.get("info", {}).get("version"), "| security:", list((d.get("components") or {}).get("securitySchemes", {}).keys()))
                for p, ops in sorted(d.get("paths", {}).items()):
                    for m, o in ops.items():
                        params_ = ",".join(x.get("name", "?") for x in o.get("parameters", []))
                        print(f"[at_probe] {m.upper():6} {p}  ({params_})")
                print("[at_probe] esquemas:", ", ".join(sorted((d.get("components") or {}).get("schemas", {}))[:60]))
                return 0
            time.sleep(3)
    print("[at_probe] ninguna convencion de clave funciono con la especificacion OpenAPI")
    return 3


if __name__ == "__main__":
    sys.exit(main())
