"""REVE: SOLO 2 peticiones (limite 5/h). Inspecciona /stats y /locations."""
import json
import os
import sys
from _common import fetch

# REVE: API interna de su web, limite de 5 peticiones/hora y sin autorizacion escrita todavia (acceso solicitado).
# No ejecutar sin permiso: exporta ALLOW_REVE_PROBE=1 solo cuando REVE lo haya autorizado.
if os.environ.get("ALLOW_REVE_PROBE") != "1":
    sys.exit("Bloqueado: ver el comentario de este fichero (GUIDE.md seccion 4).")
B = "https://www.mapareve.es/api/public/v1"
for n, u, p in [("reve_stats", B + "/stats", None), ("reve_locations", B + "/locations", {"page": 1, "per_page": 3})]:
    r = fetch(n, u, params=p, headers={"Accept": "application/json"})
    if r is not None:
        print("  headers:", {k: v for k, v in r.headers.items() if k.lower().startswith(("x-", "retry", "link"))})
        print("  body:", r.text[:1800])
