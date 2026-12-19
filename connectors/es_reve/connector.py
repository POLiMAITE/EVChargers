"""Espana: Mapa REVE (Red Electrica de Espana), API externa v1. Acceso personal por clave (x-api-key en REVE_API_KEY).

Condiciones (correo de Red Electrica): clave personal e intransferible, SIN uso comercial, mencion explicita de Red Electrica
de Espana como fuente. NO se reparten peticiones entre varias claves.
Limites oficiales: cada consulta max. 5 veces/hora + limite global (valor desconocido); maximo 100 elementos por pagina.
Por eso: pausa entre paginas, SIN reintentos ante 429 (se aborta el ciclo y se espera a la hora siguiente) y cadencia baja
(dinamico cada 30 min ~448 paginas; estatico diario ~140 paginas).
Dinamico: solo /evses/operational_status (booleano operativo/no); el estado completo (CHARGING...) solo existe por EVSE.
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from connectors.base import Connector, Fetched
from core.http import UA, HttpStatusError
from core.util import utc_today

BASE = "https://www.mapareve.es/api/external/v1"
PAGE = 100
PAUSE_S = float(os.getenv("REVE_PAUSE_S", "0.7"))  # 2026-12-06: de 1,5 a 0,7 s para acortar el barrido (~11 a ~5 min) y que el feed cambie menos mientras se pagina; vigilar 429/403
MAX_PAGES = int(os.getenv("REVE_MAX_PAGES", "700"))  # tope de seguridad (el feed real: ~450 / ~140 paginas)


RETRY_5XX = 2      # reintentos TOTALES por barrido ante 502/503/504 o error de red/timeout (el 429 NUNCA se reintenta); cada uno gasta 1 de las 5 consultas/h
RETRY_WAIT_S = 10.0


class RateLimited(Exception):
    status = 429


def _keys() -> list[str]:
    """Claves en orden de prioridad: REVE_API_KEY, REVE_API_KEY_2, REVE_API_KEY_3. Las de reserva solo se usan si la
    anterior es rechazada por ser invalida/caducada/revocada (401). NUNCA ante un 429: no se reparte el limite de uso."""
    ks = [os.getenv(n, "").strip() for n in ("REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3")]
    ks = [k for k in ks if k]
    if not ks:
        raise RuntimeError("falta REVE_API_KEY (clave personal de la API de Mapa REVE)")
    return ks


def _ts(x):
    """'2026-11-30T10:35:38.852Z' -> datetime UTC a segundos; None si no se puede interpretar."""
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00")).astimezone(timezone.utc).replace(microsecond=0)
    except (TypeError, ValueError):
        return None


MIN_COMPLETE = 0.995  # un barrido con menos del 99,5 % de total-count se rechaza (paginas perdidas o feed a medias). El feed cambia mientras se pagina (~10 min): con 99,9 % se rechazaba algun barrido sano (44.692 de 44.756 = 99,86 %); los EVSE que falten un barrido no se dan por desaparecidos hasta faltar en dos seguidos (confirm_missing)


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class EsReve(Connector):
    name = "es_reve"
    country = "ES"
    layers = ("dynamic", "static")
    cooldown_on_429 = True
    confirm_missing = True
    max_requests_per_hour = 3  # ejecuciones (barridos) por hora y fuente; protege la cuota de 5 consultas/h por pagina
    slow = True  # cadencia propia (workflow reve.yml); fuera de los ciclos por defecto
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _get(self, client, path, params):
        t0 = time.perf_counter()
        r = client.get(BASE + path, params=params)
        ms = int((time.perf_counter() - t0) * 1000)
        if r.status_code == 429:
            raise RateLimited("REVE limite de uso alcanzado (429): se aborta el ciclo, sin reintentos")
        if r.status_code >= 400:
            raise HttpStatusError(r.status_code, BASE + path)
        return r, ms

    def _pages(self, path, extra=None):
        """Itera los elementos de todas las paginas. Devuelve (lista, bytes, latencia_total_ms, ultimo_status)."""
        items, nbytes, lat, status = [], 0, 0, 200
        self.total_count = None
        keys, ki, transient = _keys(), 0, RETRY_5XX
        c = httpx.Client(headers={"User-Agent": UA, "x-api-key": keys[0]}, timeout=120, follow_redirects=True)
        try:
            page, total_pages = 1, None
            while page <= MAX_PAGES:
                try:
                    r, ms = self._get(c, path, {**(extra or {}), "page": page, "limit": PAGE})
                except HttpStatusError as e:
                    if e.status == 401 and ki + 1 < len(keys):  # clave invalida/caducada: pasa a la de reserva (un 403 podria ser un bloqueo: NO)
                        ki += 1
                        print(f"[es_reve] clave {ki} rechazada ({e.status}); se usa la clave de reserva {ki + 1}/{len(keys)}")
                        c.close()
                        c = httpx.Client(headers={"User-Agent": UA, "x-api-key": keys[ki]}, timeout=120, follow_redirects=True)
                        continue  # repite la MISMA pagina con la nueva clave
                    if e.status == 403:  # posible bloqueo (WAF): se trata como el 429 (aborta y enfria hasta la hora siguiente), no se repite cada 30 min
                        raise RateLimited("REVE devolvio 403 (posible bloqueo): se aborta el ciclo y se espera a la hora siguiente") from None
                    if e.status in (502, 503, 504) and transient > 0:  # 504 vistos en produccion: un barrido de ~5 min no debe perderse por un fallo puntual
                        transient -= 1
                        time.sleep(RETRY_WAIT_S)
                        continue
                    raise
                except httpx.TransportError:
                    if transient <= 0:
                        raise
                    transient -= 1
                    time.sleep(RETRY_WAIT_S)
                    continue
                batch = json.loads(r.content)
                if not isinstance(batch, list):
                    raise ValueError(f"respuesta inesperada en {path}: {type(batch).__name__}")
                items += batch
                nbytes += len(r.content)
                lat += ms
                status = r.status_code
                if not r.headers.get("total-pages"):
                    raise ValueError(f"respuesta sin cabecera total-pages en {path}: no se puede garantizar un barrido completo")
                total_pages = int(r.headers["total-pages"])
                if self.total_count is None and r.headers.get("total-count"):
                    self.total_count = int(r.headers["total-count"])
                if page >= total_pages or not batch:
                    break
                page += 1
                time.sleep(PAUSE_S)
            else:
                raise RuntimeError(f"tope de paginas ({MAX_PAGES}) alcanzado en {path}")
        finally:
            c.close()
        return items, nbytes, lat, status

    def _check_complete(self, n_unique):
        if not self.total_count:
            raise ValueError("respuesta sin cabecera total-count: no se puede verificar que el barrido este completo")
        if n_unique < MIN_COMPLETE * self.total_count:
            raise ValueError(f"barrido incompleto: {n_unique} frente a total-count={self.total_count}")

    def fetch_dynamic(self) -> Fetched:
        items, nbytes, lat, status = self._pages("/evses/operational_status")
        out = {}
        for e in items:
            eid, op = e.get("evse_id"), e.get("operational_status")
            if not eid:
                continue
            if isinstance(op, bool):
                raw = "true" if op else "false"
            elif isinstance(op, str) and op.strip().lower() in ("true", "false"):
                raw = op.strip().lower()
            else:  # sin dato: UNKNOWN con el original conservado. NO se descarta: un EVSE sin estado no es un EVSE retirado (evita tombstones falsos)
                raw = "null" if op is None else str(op)
            out[eid] = (self.normalize_status(raw), raw, _ts(e.get("last_operational_status_updated")))
        self._check_complete(len({e.get("evse_id") for e in items if e.get("evse_id")}))  # EVSE recibidos (aunque su estado sea nulo)
        return Fetched(out, status, lat, nbytes)

    def fetch_static(self) -> Fetched:
        items, nbytes, lat, status = self._pages("/locations")
        self._check_complete(len({loc.get("id") for loc in items}))  # contra el total-count de /locations (ubicaciones)
        rows, today = [], utc_today()
        for loc in items:
            co = loc.get("coordinates") or {}
            for e in loc.get("evses") or []:
                cons = e.get("connectors") or []
                kws = [w / 1000 for w in (_num(c.get("max_electric_power")) for c in cons) if w]
                dc = any((c.get("power_type") or "").startswith("DC") for c in cons)
                rows.append(dict(
                    source=self.name, country="ES", station_id=loc.get("id"), evse_id=e.get("evse_id"),
                    lat=_num(co.get("latitude")), lon=_num(co.get("longitude")), operator=loc.get("cpo_name"),
                    address=loc.get("address"), postcode=loc.get("postal_code"), municipality=loc.get("city"),
                    region=loc.get("region"), max_power_kw=max(kws) if kws else None,
                    current_type="DC" if dc else ("AC" if any((c.get("power_type") or "").startswith("AC") for c in cons) else None),
                    connector_types=";".join(sorted({c.get("standard") or "" for c in cons})),
                    access_24h=None, tariff_ids=None, capture_date=today))
        return Fetched(rows, status, lat, nbytes)
