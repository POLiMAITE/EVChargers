"""Dinamarca, solo la parte de Spirii: feed AFIR publico (DATEX II v3 en JSON, sin clave). No es todo el pais.

Cada peticion devuelve como mucho 1000 ubicaciones e ignora `offset`, asi que se pide operador a operador (`cpoId`).
La lista de operadores procede de github.com/zipel/ChargingPrices (2026-10-23) y puede quedarse corta si Spirii suma otros.
Si un operador falla, falla la captura entera: un barrido parcial pareceria una retirada de puntos.
`evse_id` = `idG` del punto tal cual lo publica la fuente. Limite documentado: 120 peticiones/min.
Licencia sin confirmar (los datos no se publican en la web). Los precios vienen en el estado y aun no se guardan.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://api.spirii.com/v2/afir/"
CPO_IDS = (1, 4, 7, 8, 10, 16, 20, 25, 36, 37, 44, 47, 50, 56, 57, 59, 83, 84, 90, 99, 106, 140)  # el 17 es de pruebas
PAGE_CAP = 1000
PAUSE_S = 1.0


def _find(o, key):
    """Todos los elementos de las listas `key`, a cualquier profundidad (tabla y estado usan envoltorios distintos)."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key and isinstance(v, list):
                yield from v
            else:
                yield from _find(v, key)
    elif isinstance(o, list):
        for x in o:
            yield from _find(x, key)


def _value(d):
    return d.get("value") if isinstance(d, dict) else None


def _first(d):
    vals = (d or {}).get("values") or []
    return (vals[0].get("value") or "").strip() or None if vals else None


def _point(rp):
    return rp.get("aegiElectricChargingPoint") or rp.get("aegiElectricChargingPointStatus") or {}


def parse_table(doc, today):
    rows = []
    for site in _find(doc, "energyInfrastructureSite"):
        loc = (site.get("locationReference") or {}).get("locAreaLocation") or {}
        xy = loc.get("coordinatesForDisplay") or {}
        address = ((loc.get("locLocationExtensionG") or {}).get("FacilityLocation") or {}).get("address") or {}
        street = next((_first(a.get("text")) for a in address.get("addressLine") or [] if _value(a.get("type")) == "street"), None)
        operator = _first(((site.get("operator") or {}).get("afacAnOrganisation") or {}).get("name"))
        for st in site.get("energyInfrastructureStation") or []:
            for rp in st.get("refillPoint") or []:
                p = _point(rp)
                if not p.get("idG"):
                    continue
                types, kw = [], None
                for c in p.get("connector") or []:
                    t = _value(c.get("connectorType"))
                    if t and t not in types:
                        types.append(t)
                    if isinstance(c.get("maxPowerAtSocket"), (int, float)):
                        w = round(c["maxPowerAtSocket"] / 1000, 2)
                        kw = w if kw is None else max(kw, w)
                current = (_value(p.get("currentType")) or "").upper()
                rows.append(dict(
                    source="dk_spirii", country="DK", station_id=st.get("idG"), evse_id=p["idG"],
                    lat=xy.get("latitude"), lon=xy.get("longitude"), operator=operator, address=street,
                    postcode=address.get("postcode"), municipality=_first(address.get("city")), region=None, max_power_kw=kw,
                    current_type=current if current in ("AC", "DC") else None, connector_types=";".join(types) or None,
                    access_24h=None, tariff_ids=None, capture_date=today))
    return rows


def parse_status(doc):
    """(evse_id, status_raw, instante de la fuente o None)."""
    for rp in _find(doc, "refillPointStatus"):
        p = _point(rp)
        eid = (p.get("reference") or {}).get("idG")
        if not eid:
            continue
        try:
            ts = datetime.fromisoformat(p["lastUpdated"].replace("Z", "+00:00"))
            ts = ts.astimezone(timezone.utc).replace(microsecond=0) if ts.tzinfo else None
        except (KeyError, AttributeError, ValueError):
            ts = None
        yield eid, _value(p.get("status")), ts


class DkSpirii(Connector):
    name = "dk_spirii"
    country = "DK"
    layers = ("static", "dynamic")
    slow = True  # 22 peticiones espaciadas: workflow propio (dk.yml)
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _sweep(self, publication, parse):
        items, nbytes, ms, full = [], 0, 0, []
        for i, cpo in enumerate(CPO_IDS):
            if i:
                time.sleep(PAUSE_S)
            r = http.get(BASE + publication, params={"cpoId": cpo, "countryIsos": "DK"}, timeout=120)
            doc = json.loads(r.content)
            key = "energyInfrastructureSite" if publication.endswith("tables") else "energyInfrastructureSiteStatus"
            if sum(1 for _ in _find(doc, key)) >= PAGE_CAP:
                full.append(cpo)
            items += list(parse(doc))
            nbytes += len(r.content)
            ms += r.latency_ms
        notes = {"warning": f"operadores en el tope de {PAGE_CAP} ubicaciones (puede faltar parte): {full}"} if full else {}
        return items, ms, nbytes, notes

    def fetch_static(self) -> Fetched:
        today = utc_today()
        rows, ms, nbytes, notes = self._sweep("energy-infrastructure-tables", lambda d: parse_table(d, today))
        return Fetched(rows, 200, ms, nbytes, notes)

    def fetch_dynamic(self) -> Fetched:
        items, ms, nbytes, notes = self._sweep("energy-infrastructure-statuses", parse_status)
        data = {eid: (self.normalize_status(raw), str(raw), ts) for eid, raw, ts in items}
        return Fetched(data, 200, ms, nbytes, notes)
