"""Suiza: plataforma nacional ich-tanke-strom.ch / «recharge my car» (BFE/SFOE), API OCPI 2.3 abierta.

Migracion (2026-12-18 ~06:19 UTC): el BFE vacio los ficheros OICP antiguos de data.geo.admin.ch (`.../oicp/...`) y paso a una
API OCPI nueva sin autenticacion: https://api.emobility-prod.prometheon.bfe.admin.ch/ocpi/ (limite 2000 peticiones/5 min por IP;
un 403 sin cuerpo indica bloqueo temporal del WAF). Documentacion: github.com/SFOE/ichtankestrom_Documentation.

- Catalogo: /locations y tarifas: /tariffs (paginados con limit/offset; cabeceras X-Total-Count y Link). Los precios OCPI son SIN IVA
  segun la especificacion (cada componente trae `vat`, 8,1 % en CH, dentro de `elements_json`); la fuente no lo declara aparte,
  por eso `tax_included` queda vacio. Hay tarifas en otras monedas (AED, EUR, GBP...) de CPO extranjeros: se conservan tal cual.
- Estado en vivo: /status?date_from=... (maximo 5000 por peticion, sin cabeceras de paginacion; ordenado por recepcion).
  El estado embebido en /locations es el «inicial» y esta desactualizado (medido el 2026-12-19: mediana de ~32 dias), por eso
  NO se usa. Los registros de /status no traen `evse_id`, solo location_id + evse_uid: se cruzan con /locations.
- A diferencia del feed OICP antiguo, OCPI distingue CHARGING (ruptura de serie: antes solo existia «Occupied»).
Licencia: uso abierto con cita de la fuente; el uso comercial requiere permiso del titular (BFE).
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from connectors.base import Fetched
from connectors.ocpi_common import OcpiConnector
from core import http

BASE = "https://api.emobility-prod.prometheon.bfe.admin.ch/ocpi/"
HEADERS = {"Accept": "application/json"}
LOC_PAGE = 1000          # maximo permitido por la API en /locations
MAX_LOC_PAGES = 20       # tope de seguridad por recurso paginado (2026-12-19: 5 paginas de ubicaciones, 4 de tarifas)
STATUS_PAGE = 5000       # maximo permitido en /status
MAX_STATUS_PAGES = 20    # tope de seguridad (2026-12-22: ~12,5k EVSE con estado = 3-4 paginas; el catalogo sigue creciendo)
STATUS_EPOCH = "2020-01-01T00:00:00Z"
# /status va ordenado por instante de RECEPCION y last_updated <= recepcion, asi que date_from = max(last_updated) de la pagina no se salta nada; el solape es solo
# un margen. Con 1 h (version inicial) el cursor retrocedia cuando habia >5000 actualizaciones/h y se agotaban las paginas (2026-12-21/22: 'mas de 12 paginas')
STATUS_OVERLAP = timedelta(minutes=5)
# Fraccion minima de EVSE del catalogo con estado: solo una comprobacion de cordura. NO es la proteccion frente a feeds parciales (eso es PartialFeedError del CDC,
# 50 % del estado anterior): el catalogo crece al conectarse operadores sin estado en tiempo real (11.924 -> 18.487 EVSE el 2026-12-21; cobertura 85 % -> 67 %)
# y un umbral relativo al catalogo rechazaba capturas sanas.
MIN_COVERAGE = 0.3


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _data(r, kind: str) -> list:
    """Cuerpo OCPI valido (status_code 1000 y `data` lista) o ValueError: nunca se parsea una pagina de error."""
    doc = json.loads(r.content)
    if doc.get("status_code") != 1000 or not isinstance(doc.get("data"), list):
        raise ValueError(f"{kind}: respuesta OCPI no valida (status_code={doc.get('status_code')})")
    return doc["data"]


def _agg(latency_ms: int, nbytes: int) -> http.HttpResult:
    """Resultado agregado de varias peticiones (OcpiConnector._nb lee `nbytes`)."""
    r = http.HttpResult(b"", 200, latency_ms)
    r.nbytes = nbytes
    return r


class ChIchTankeStrom(OcpiConnector):
    name = "ch_ichtanke"
    country = "CH"
    layers = ("dynamic", "static", "tariffs")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _paged(self, route):
        """Todos los objetos de /locations o /tariffs. Rechaza el barrido si faltan paginas (X-Total-Count)."""
        items, offset, nbytes, lat, total = [], 0, 0, 0, None
        for _ in range(MAX_LOC_PAGES):
            r = http.get(BASE + route, params={"limit": LOC_PAGE, "offset": offset}, headers=HEADERS, timeout=120)
            page = _data(r, route)
            items += page
            nbytes += len(r.content)
            lat += r.latency_ms
            total = int(r.headers.get("x-total-count") or 0) or total
            if not page or 'rel="next"' not in r.headers.get("link", ""):
                break
            offset += len(page)  # una pagina puede traer menos de `limit` objetos: se sigue desde lo realmente recibido
        else:
            raise ValueError(f"{route}: mas de {MAX_LOC_PAGES} paginas")
        if total and len(items) < total:
            raise ValueError(f"{route}: paginacion incompleta ({len(items)} de {total})")
        return items, _agg(lat, nbytes)

    def _locations_all(self):
        return self._paged("locations")

    def _status_all(self):
        """Estado actual de todos los EVSE: /status paginado por cursor `date_from` (solapado 1 h); gana el last_updated mas reciente."""
        seen, cursor, nbytes, lat = {}, STATUS_EPOCH, 0, 0
        for _ in range(MAX_STATUS_PAGES):
            r = http.get(BASE + "status", params={"date_from": cursor, "limit": STATUS_PAGE}, headers=HEADERS, timeout=120)
            page = _data(r, "status")
            nbytes += len(r.content)
            lat += r.latency_ms
            for s in page:
                k = (s.get("country_code"), s.get("party_id"), s.get("location_id"), s.get("evse_uid"))
                if k not in seen or _ts(s.get("last_updated") or STATUS_EPOCH) >= _ts(seen[k].get("last_updated") or STATUS_EPOCH):
                    seen[k] = s
            if len(page) < STATUS_PAGE:
                return seen, _agg(lat, nbytes)
            stamps = [_ts(s["last_updated"]) for s in page if s.get("last_updated")]
            if not stamps:
                raise ValueError("status: pagina completa sin last_updated, no se puede avanzar el cursor")
            nxt = min(max(stamps), datetime.now(timezone.utc)) - STATUS_OVERLAP
            if nxt <= _ts(cursor):
                raise ValueError("status: el cursor date_from no avanza")
            cursor = nxt.strftime("%Y-%m-%dT%H:%M:%SZ")
        raise ValueError(f"status: mas de {MAX_STATUS_PAGES} paginas")

    def fetch_dynamic(self) -> Fetched:
        locs, r_loc = self._locations_all()
        idmap = {}  # (pais CPO, party, ubicacion, uid del EVSE) -> evse_id (el mismo identificador que la capa estatica)
        for loc in locs:
            for e in loc.get("evses") or []:
                eid = e.get("evse_id") or e.get("uid")
                if eid:
                    idmap[(loc.get("country_code"), loc.get("party_id"), loc.get("id"), e.get("uid"))] = eid
        seen, r_st = self._status_all()
        out, newest, sin_id = {}, {}, 0
        for k, s in seen.items():
            eid = idmap.get(k)
            if not eid:
                sin_id += 1  # estado de un EVSE que ya no esta en el catalogo: sin evse_id fiable, no se inventa
                continue
            ts = _ts(s.get("last_updated") or STATUS_EPOCH)
            if eid in out and ts < newest[eid]:
                continue  # evse_id duplicado en el catalogo: se conserva el estado mas reciente
            raw = s.get("status")
            # 3.er elemento: instante del ultimo cambio que declara la fuente (src_ts_utc); no decide si hay evento (solo status/raw)
            out[eid] = (self.normalize_status(raw), raw, ts.replace(microsecond=0) if s.get("last_updated") else None)
            newest[eid] = ts
        catalogo = len(set(idmap.values()))
        if not out:
            raise ValueError("respuesta vacia")
        if catalogo and len(out) < MIN_COVERAGE * catalogo:
            raise ValueError(f"estado parcial: {len(out)} EVSE con estado de {catalogo} del catalogo")
        notes = dict(locations=len(locs), evse_catalogo=catalogo, evse_con_estado=len(out), estados_sin_catalogo=sin_id)
        return Fetched(out, 200, r_loc.latency_ms + r_st.latency_ms, r_loc.nbytes + r_st.nbytes, notes)

    def _load(self, kind):  # OcpiConnector.fetch_static / fetch_tariffs piden aqui su recurso
        return self._paged("tariffs" if kind == "tariffs" else "locations")

    def fetch_static(self) -> Fetched:
        f = super().fetch_static()
        for row in f.data:
            row["country"] = self.country  # la fuente es suiza: `country` es el de la fuente, no el del CPO (FR*073... opera en CH)
            for k in ("address", "postcode", "municipality"):
                if isinstance(row.get(k), str):
                    row[k] = row[k].strip()  # la API trae tabuladores y espacios finales
        return f
