"""Sonda de E-Control Austria (Ladestellenverzeichnis). Se ejecuta SOLO en Actions (workflow `probe-at`), donde vive AT_ECONTROL_API_KEY.

Comprueba las dos publicaciones DATEX II nacionales (catalogo y estado) con las cabeceras `Apikey` y `Referer` (la web registrada). Rutas vistas en el proyecto
publico ev-map. Hace 2 peticiones y escribe SOLO recuentos (etiquetas XML, valores de estado y cuantos ids de estado casan con el catalogo); nunca la clave.
Uso: AT_ECONTROL_API_KEY=... [AT_REFERER=...] python probes/at_probe.py
"""
import io
import os
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter

import httpx

BASE = "https://api.e-control.at/charge/1.0/datex2/v3.5/"
UA = "ev-charging-research-probe/0.1 (academic study)"
DEFAULT_REFERER = "https://polimaite.github.io/EVChargers/"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def analyse(body: bytes):
    """(histograma de etiquetas, ids de refillPoint, ids referenciados por refillPointStatus, valores de status, publicationTime)."""
    tags, ids, refs, status, when = Counter(), set(), [], Counter(), None
    for _, e in ET.iterparse(io.BytesIO(body), events=("end",)):
        name = _local(e.tag)
        tags[name] += 1
        if name == "refillPoint" and e.get("id"):
            ids.add(e.get("id"))
        elif name == "refillPointStatus":
            ref = next((c.get("id") for c in e if _local(c.tag) == "reference" and c.get("id")), None) or e.get("id")
            refs.append(ref)
            status[next((c.text for c in e if _local(c.tag) == "status"), None)] += 1
        elif name == "publicationTime" and when is None:
            when = e.text
    return tags, ids, refs, status, when


def main() -> int:
    key = os.getenv("AT_ECONTROL_API_KEY", "").strip()
    if not key:
        print("[at_probe] falta AT_ECONTROL_API_KEY")
        return 1
    headers = {"User-Agent": UA, "Accept": "application/xml", "Apikey": key, "Referer": os.getenv("AT_REFERER", "").strip() or DEFAULT_REFERER}
    table_ids: set = set()
    with httpx.Client(timeout=240, follow_redirects=True, headers=headers) as c:
        for path in ("energy-infrastructure-table-publication", "energy-infrastructure-status-publication"):
            t0 = time.time()
            r = c.get(BASE + path)
            print(f"[at_probe] {path}: HTTP {r.status_code} ({len(r.content)} bytes, {r.headers.get('content-type', '')[:40]}, {time.time() - t0:.0f} s)")
            if r.status_code != 200:
                print("[at_probe]   cuerpo:", r.text[:160].replace(key, "***").replace("\n", " "))
                return 3
            tags, ids, refs, status, when = analyse(r.content)
            print(f"[at_probe]   publicationTime={when}")
            print("[at_probe]   etiquetas:", ", ".join(f"{k}={v}" for k, v in tags.most_common(28)))
            if path.startswith("energy-infrastructure-table"):
                table_ids = ids
                print(f"[at_probe]   refillPoint con id: {len(ids)}")
            else:
                print(f"[at_probe]   refillPointStatus: {len(refs)} | estados: {status.most_common(12)}")
                print(f"[at_probe]   ids de estado que casan con el catalogo: {sum(1 for x in refs if x in table_ids)} de {len(refs)}")
            time.sleep(3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
