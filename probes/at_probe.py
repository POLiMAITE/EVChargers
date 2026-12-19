"""Sonda de E-Control Austria (Ladestellenverzeichnis). Se ejecuta SOLO en Actions (workflow `probe-at`), donde vive AT_ECONTROL_API_KEY.

Prueba, con pausa y como maximo ~14 peticiones, combinaciones de (ruta de documentacion OpenAPI) x (convencion de cabecera de clave) y escribe SOLO
la forma de la respuesta: codigo, tipo, tamano y, si es un JSON corto de error, su texto (con la clave enmascarada). Si una combinacion da 200 con
OpenAPI imprime rutas, metodos y nombres de parametros. Nunca imprime la clave ni cabeceras de peticion. Uso: AT_ECONTROL_API_KEY=... python probes/at_probe.py
"""
import os
import sys
import time

import httpx

BASE = "https://api.e-control.at/charge/1.0"
DOC_PATHS = ["/v3/api-docs/public-api", "/v3/api-docs", "/v2/api-docs"]
UA = "ev-charging-research-probe/0.1 (academic study)"


def _mask(text: str, key: str) -> str:
    return text.replace(key, "***")


def _show_openapi(d, key):
    print("[at_probe] info:", d.get("info", {}).get("title"), d.get("info", {}).get("version"), "| security:", list((d.get("components") or {}).get("securitySchemes", {}).keys()))
    print("[at_probe] securitySchemes:", _mask(str((d.get("components") or {}).get("securitySchemes")), key)[:400])
    for p, ops in sorted(d.get("paths", {}).items()):
        for m, o in ops.items():
            print(f"[at_probe] {m.upper():6} {p}  ({','.join(x.get('name', '?') for x in o.get('parameters', []))})")
    print("[at_probe] esquemas:", ", ".join(sorted((d.get('components') or {}).get('schemas', {}))[:60]))


def main() -> int:
    key = os.getenv("AT_ECONTROL_API_KEY", "").strip()
    if not key:
        print("[at_probe] falta AT_ECONTROL_API_KEY")
        return 1
    conv = [("Authorization: Bearer", {"Authorization": f"Bearer {key}"}, None), ("Authorization: <clave>", {"Authorization": key}, None),
            ("Authorization: ApiKey", {"Authorization": f"ApiKey {key}"}, None), ("x-api-key", {"x-api-key": key}, None),
            ("X-Auth-Token", {"X-Auth-Token": key}, None), ("query api_key", {}, {"api_key": key}), ("query key", {}, {"key": key})]
    n = 0
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": UA, "Accept": "application/json"}) as c:
        for path in DOC_PATHS:
            for name, headers, params in conv:
                if n >= 14:
                    print("[at_probe] tope de peticiones alcanzado")
                    return 3
                n += 1
                r = c.get(BASE + path, headers=headers, params=params)
                body = r.text if len(r.content) < 400 and "json" in r.headers.get("content-type", "") else ""
                print(f"[at_probe] {path} + '{name}': HTTP {r.status_code} ({len(r.content)} bytes, {r.headers.get('content-type', '')[:30]}) {_mask(body, key)[:200]}")
                if r.status_code == 200:
                    try:
                        _show_openapi(r.json(), key)
                        return 0
                    except ValueError:
                        print("[at_probe] 200 pero no es JSON:", _mask(r.text[:200], key))
                        return 2
                time.sleep(2)
    print("[at_probe] ninguna combinacion funciono")
    return 3


if __name__ == "__main__":
    sys.exit(main())
