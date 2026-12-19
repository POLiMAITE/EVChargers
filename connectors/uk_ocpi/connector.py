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

import httpx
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
    if kind == "token_raw":
        return {"Authorization": f"Token {secret}"}
    if kind == "bearer":
        return {"Authorization": f"Bearer {secret}"}
    if kind == "basic":
        return {"Authorization": "Basic " + base64.b64encode(secret.encode()).decode()}
    if kind == "header":  # cabecera personalizada (p. ej. GRIDSERVE: ec-subscription-key)
        name = feed.get("header")
        if not name:
            raise ValueError(f"feed {feed['id']}: auth header requiere la clave `header` (nombre de la cabecera)")
        return {name: secret}
    raise ValueError(f"feed {feed['id']}: auth desconocida {kind}")


class UkOcpi(OcpiConnector):
    name = "uk_ocpi"
    country = "GB"
    layers = ("dynamic", "static", "tariffs")
    slow = True               # no entra en los ciclos por defecto: workflow propio (uk.yml)
    confirm_missing = True    # feeds paginados sobre datos vivos
    cooldown_on_429 = True
    max_requests_per_hour = 4
    budget_per_layer = True   # 2026-12-19: static/tariffs diarios chocaban con los 2 barridos dinamicos (RateLimitExceeded 4/4) y se perdian las tarifas
    mapping_file = HERE / "mapping.yaml"

    def _get_page(self, feed, target, params):
        retry_429 = int(feed.get("retry_429", 0))
        hdrs = _headers(feed) | {"Accept": "application/json"}
        n429 = 0
        while True:
            try:
                return http.get(target, headers=hdrs, params=params, timeout=120, retries=1)
            except http.HttpStatusError as e:
                if e.status in (403, 429):
                    raise RateLimited(f"{feed['id']}: HTTP {e.status} (bloqueo o cuota); se espera a la hora siguiente") from e
                raise
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 429:
                    raise
                if n429 >= retry_429:
                    raise RateLimited(f"{feed['id']}: HTTP 429 (bloqueo o cuota); se espera a la hora siguiente") from None
                ra = (e.response.headers.get("retry-after") or "").strip()
                wait = min(90, int(ra)) if ra.isdigit() else min(65, 20 * (n429 + 1))
                time.sleep(wait)
                n429 += 1

    def _fetch_feed(self, feed, url=None, *, filter_publish=True):
        target = url or feed["url"]
        limit, offset, items, total, nbytes, ms, ids = int(feed.get("limit", 100)), 0, [], None, 0, 0, set()
        paginate = feed.get("paginate", True)  # False: el feed devuelve todo de una vez e ignora offset/limit (GRIDSERVE)
        pause = float(feed.get("pause_s", PAUSE_S)) if PAUSE_S > 0 else 0.0
        for _ in range(MAX_PAGES):
            r = self._get_page(feed, target, {"offset": offset, "limit": limit} if paginate else None)
            doc = json.loads(r.content)
            batch = doc.get("data", []) if isinstance(doc, dict) else doc
            nbytes += len(r.content); ms += r.latency_ms
            hdr = getattr(r, "headers", None) or {}
            if total is None and hdr.get("x-total-count"):
                total = int(hdr["x-total-count"])
            new_ids = {item.get("id") for item in batch} - ids
            ids |= new_ids  # la completitud cuenta lo recibido, publicado o no
            items += [item for item in batch if (not filter_publish or item.get("publish", True))]
            offset += len(batch)
            if not paginate:
                break
            if total is None and not new_ids:  # defensa: la API ignora offset/limit y repite las mismas paginas
                break
            if not batch or (total is not None and offset >= total) or len(batch) < limit and total is None:
                break
            if pause:
                time.sleep(pause)
        if total is not None:
            got = len(ids)
            if got < MIN_COMPLETE * total:
                raise ValueError(f"feed {feed['id']}: barrido incompleto: {got} frente a X-Total-Count={total}")
        return items, nbytes, ms

    def _load(self, kind):
        url_key = "tariffs_url" if kind == "tariffs" else "url"
        feeds = [f for f in load_feeds() if f.get("enabled") and f.get(url_key)]
        if not feeds:
            raise RuntimeError(f"no hay ningun feed activo con {url_key} en connectors/uk_ocpi/feeds.yaml")
        items, nbytes, ms, seen = [], 0, 0, set()
        for i, feed in enumerate(feeds):
            if i:
                time.sleep(PAUSE_S)
            got, nb, t = self._fetch_feed(feed, url=feed[url_key], filter_publish=(kind != "tariffs"))
            nbytes += nb; ms += t
            for item in got:  # un mismo punto/tarifa puede llegar por dos vias (operador y agregador): se conserva el primero
                key = (item.get("party_id"), item.get("id"))
                if key not in seen:
                    seen.add(key); items.append(item)
        return items, _Res(nbytes, ms)
