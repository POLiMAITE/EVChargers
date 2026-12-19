"""Utilidades OCPI 2.2.x compartidas (Paises Bajos/NDW, Irlanda/TII...)."""
import json

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

def connector_kw(c: dict):
    """kW de un conector OCPI: max_electric_power (W); si falta, voltaje x amperaje (x3 en AC trifasico)."""
    w = _num(c.get("max_electric_power"))
    if w:
        return w / 1000
    v, a = _num(c.get("max_voltage")), _num(c.get("max_amperage"))
    if v and a:
        return v * a * (3 if c.get("power_type") == "AC_3_PHASE" else 1) / 1000
    return None


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class OcpiConnector(Connector):
    """Subclases definen: name, country, layers y _locations(kind) -> iterable de dicts location OCPI."""

    def _load(self, kind):  # kind: static|dynamic|tariffs -> (json, HttpResult)
        raise NotImplementedError

    @staticmethod
    def _nb(r):  # bytes descargados (un resultado agregado de varias peticiones lo informa en `nbytes`)
        return getattr(r, "nbytes", None) or len(r.content)

    def _locations(self, doc):
        return doc

    def _tariffs(self, doc):
        return doc

    def fetch_dynamic(self) -> Fetched:
        doc, r = self._load("dynamic")
        out = {}
        for loc in self._locations(doc):
            for e in loc.get("evses") or []:
                eid = e.get("evse_id") or e.get("uid")
                if eid:
                    raw = e.get("status")
                    out[eid] = (self.normalize_status(raw), raw)
        return Fetched(out, r.status, r.latency_ms, self._nb(r))

    def fetch_static(self) -> Fetched:
        doc, r = self._load("static")
        rows, today = [], utc_today()
        for loc in self._locations(doc):
            co = loc.get("coordinates") or {}
            op = (loc.get("operator") or {}).get("name") or loc.get("party_id")
            tz24 = (loc.get("opening_times") or {}).get("twentyfourseven")
            for e in loc.get("evses") or []:
                cons = e.get("connectors") or []
                kws = [k for k in (connector_kw(c) for c in cons) if k]
                dc = any((c.get("power_type") or "").startswith("DC") for c in cons)
                tids = sorted({t for c in cons for t in (c.get("tariff_ids") or [])})
                rows.append(dict(
                    source=self.name, country=loc.get("country_code") or self.country, station_id=loc.get("id"),
                    evse_id=e.get("evse_id") or e.get("uid"), lat=_num(co.get("latitude")), lon=_num(co.get("longitude")),
                    operator=op, address=loc.get("address"), postcode=loc.get("postal_code"),
                    municipality=loc.get("city"), region=loc.get("state") or None,
                    max_power_kw=max(kws) if kws else None, current_type=("DC" if dc else ("AC" if any((c.get("power_type") or "").startswith("AC") for c in cons) else None)),
                    connector_types=";".join(c.get("standard") or "" for c in cons), access_24h=tz24,
                    tariff_ids=";".join(tids) or None, capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, self._nb(r))

    def fetch_tariffs(self) -> Fetched:
        doc, r = self._load("tariffs")
        rows, today = [], utc_today()
        for t in self._tariffs(doc):
            comps = [(c.get("type"), _num(c.get("price"))) for el in t.get("elements") or []
                     for c in el.get("price_components") or []]
            pick = lambda k: next((p for ty, p in comps if ty == k), None)
            windowed = any(el.get("restrictions") for el in t.get("elements") or [])
            rows.append(dict(
                source=self.name, tariff_id=t.get("id"), party_id=t.get("party_id"), currency=t.get("currency"),
                price_energy_kwh=pick("ENERGY"), price_time_h=pick("TIME"), price_flat=pick("FLAT"),
                has_time_windows=windowed, elements_json=json.dumps(t.get("elements"), separators=(",", ":")),
                capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, self._nb(r))
