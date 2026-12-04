"""REVE: SOLO 2 peticiones (limite 5/h). Inspecciona /stats y /locations."""
import json
from _common import fetch
B = "https://www.mapareve.es/api/public/v1"
for n, u, p in [("reve_stats", B + "/stats", None), ("reve_locations", B + "/locations", {"page": 1, "per_page": 3})]:
    r = fetch(n, u, params=p, headers={"Accept": "application/json"})
    if r is not None:
        print("  headers:", {k: v for k, v in r.headers.items() if k.lower().startswith(("x-", "retry", "link"))})
        print("  body:", r.text[:1800])
