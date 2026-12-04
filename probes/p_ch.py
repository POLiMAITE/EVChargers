"""Suiza ich-tanke-strom.ch (BFE) - estatico y estado (OICP)."""
import json
from _common import fetch
BASE = "https://data.geo.admin.ch/ch.bfe.ladestellen-elektromobilitaet/"
for n, u in [("ch_static", BASE + "data/oicp/ch.bfe.ladestellen-elektromobilitaet.json"),
             ("ch_status", BASE + "status/oicp/ch.bfe.ladestellen-elektromobilitaet.json")]:
    r = fetch(n, u)
    if r is not None and r.status_code == 200:
        try:
            d = r.json()
            print("  keys:", list(d)[:5] if isinstance(d, dict) else type(d))
            print("  sample:", json.dumps(d, ensure_ascii=False)[:600])
        except Exception as e:
            print("  parse error", e)
