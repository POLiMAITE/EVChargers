"""Reino Unido: agregador propio de feeds OCPI 2.2.1 de operadores (Public Charge Point Regulations 2023, datos abiertos bajo OGL).

No hay un registro nacional abierto, asi que cada operador es un feed (feeds.yaml). Un feed puede ser anonimo o requerir una clave que
el operador concede por solicitud (variable de entorno UK_<OPERADOR>_TOKEN). Solo se usan los feeds `enabled: true` con URL.
Los feeds se descargan en serie con pausa (un WAF de char.gy devolvio 403 a esta IP tras ~8 peticiones seguidas): un 403 o un 429 se
tratan como cuota agotada (enfriamiento hasta la hora siguiente). Si un feed falla, falla todo el barrido: asi no se marcan como
desaparecidos los EVSE de un operador que simplemente no respondio.
"""
import base64
import json
import os
import time
from pathlib import Path

import yaml

from connectors.ocpi_common import OcpiConnector
from core import http

PAUSE_S = float(os.getenv("UK_PAUSE_S", "2.0"))  # 1 peticion cada 2 s: el WAF de char.gy bloqueo a esta IP con ~8 seguidas sin pausa
MAX_PAGES = 500
MIN_COMPLETE = 0.995
HERE = Path(__file__).parent


class RateLimited(Exception):
    status = 429


class _Res:  # resultado agregado de un barrido: lo que espera OcpiConnector (status, latency_ms) y los bytes descargados
    def __init__(self, nbytes, ms):
        self.content, self.status, self.latency_ms, self.nbytes = b"", 200, ms, nbytes


def load_feeds(path=None):
    d = yaml.safe_load(Path(path or HERE / "feeds.yaml").read_text(encoding="utf-8"))
    return d["feeds"]


def _headers(feed):
    kind = feed.get("auth", "none")
    if kind == "none":
        return {}
    secret = os.getenv(feed.get("env", ""), "").strip()
    if not secret:
        raise RuntimeError(f"feed {feed['id']}: falta la variable {feed.get('env')} (ver docs/UK_OPERATORS.md)")
    if kind == "token":
        return {"Authorization": "Token " + base64.b64encode(secret.encode()).decode()}
    if kind == "basic":
        return {"Authorization": "Basic " + base64.b64encode(secret.encode()).decode()}
    raise ValueError(f"feed {feed['id']}: auth desconocida {kind}")


class UkOcpi(OcpiConnector):
    name = "uk_ocpi"
    country = "GB"
    layers = ("dynamic", "static")
    slow = True               # no entra en los ciclos por defecto: workflow propio (uk.yml)
    confirm_missing = True    # feeds paginados sobre datos vivos
    cooldown_on_429 = True
    max_requests_per_hour = 2
    mapping_file = HERE / "mapping.yaml"

    def _fetch_feed(self, feed):
        limit, offset, locs, total, nbytes, ms, ids = int(feed.get("limit", 100)), 0, [], None, 0, 0, set()
        for _ in range(MAX_PAGES):
            try:
                r = http.get(feed["url"], headers=_headers(feed) | {"Accept": "application/json"},
                             params={"offset": offset, "limit": limit}, timeout=120, retries=1)
            except http.HttpStatusError as e:
                if e.status in (403, 429):
                    raise RateLimited(f"{feed['id']}: HTTP {e.status} (bloqueo o cuota); se espera a la hora siguiente") from e
                raise
            doc = json.loads(r.content)
            batch = doc.get("data", []) if isinstance(doc, dict) else doc
            nbytes += len(r.content); ms += r.latency_ms
            hdr = getattr(r, "headers", None) or {}
            if total is None and hdr.get("x-total-count"):
                total = int(hdr["x-total-count"])
            ids |= {loc.get("id") for loc in batch}  # la completitud cuenta lo recibido, publicado o no
            locs += [loc for loc in batch if loc.get("publish", True)]
            offset += len(batch)
            if not batch or (total is not None and offset >= total) or len(batch) < limit and total is None:
                break
            time.sleep(PAUSE_S)
        if total is not None:
            got = len(ids)
            if got < MIN_COMPLETE * total:
                raise ValueError(f"feed {feed['id']}: barrido incompleto: {got} frente a X-Total-Count={total}")
        return locs, nbytes, ms

    def _load(self, kind):
        feeds = [f for f in load_feeds() if f.get("enabled") and f.get("url")]
        if not feeds:
            raise RuntimeError("no hay ningun feed activo en connectors/uk_ocpi/feeds.yaml")
        locs, nbytes, ms, seen = [], 0, 0, set()
        for i, feed in enumerate(feeds):
            if i:
                time.sleep(PAUSE_S)
            got, nb, t = self._fetch_feed(feed)
            nbytes += nb; ms += t
            for loc in got:  # un mismo punto puede llegar por dos vias (operador y agregador): se conserva el primero
                key = (loc.get("party_id"), loc.get("id"))
                if key not in seen:
                    seen.add(key); locs.append(loc)
        return locs, _Res(nbytes, ms)
