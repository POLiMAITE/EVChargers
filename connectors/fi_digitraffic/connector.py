"""Finlandia: Fintraffic Digitraffic AFIR (abierto, sin clave; se recomienda cabecera Digitraffic-User)."""
import json
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://afir.digitraffic.fi/api/charging-network/v1/"
HDR = {"Digitraffic-User": "EVChargers-academic-research"}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class FiDigitraffic(Connector):
    name = "fi_digitraffic"
    country = "FI"
    layers = ("dynamic", "static", "tariffs")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def fetch_dynamic(self) -> Fetched:
        r = http.get(BASE + "locations/statuses/all", headers=HDR)
        out = {}
        skipped = 0
        for s in json.loads(r.content)["statuses"]:
            if not isinstance(s, dict) or not s.get("evseId"):
                skipped += 1  # un registro malformado no debe abortar toda la captura
                continue
            out[s["evseId"]] = (self.normalize_status(s.get("status")), s.get("status"))
        return Fetched(out, r.status, r.latency_ms, len(r.content), {"registros_saltados": skipped} if skipped else {})

    def fetch_static(self) -> Fetched:
        r = http.get(BASE + "locations/all", headers=HDR, timeout=300)
        rows, today = [], utc_today()
        for f in json.loads(r.content)["features"]:
            try:
                p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
            except (KeyError, TypeError, ValueError):  # geometria o propiedades ausentes/malformadas: se salta la ubicacion
                continue
            op = ((p.get("operator") or {}).get("details") or {}).get("name") or (p.get("operator") or {}).get("partyId")
            a = p.get("address") or {}
            tz24 = (p.get("openingTimes") or {}).get("twentyFourSeven")
            for e in p.get("evses") or []:
                cons = e.get("connectors") or []
                kws = [w / 1000 for w in (_num(c.get("maxElectricPower")) for c in cons) if w]  # tolera cadenas/nulos
                dc = any((c.get("powerType") or "").startswith("DC") for c in cons)
                tids = sorted({t for c in cons for t in (c.get("tariffIds") or [])})
                rows.append(dict(
                    source=self.name, country="FI", station_id=p.get("id"), evse_id=e.get("id"), lat=lat, lon=lon,
                    operator=op, address=a.get("street"), postcode=a.get("postalCode"), municipality=a.get("city"),
                    region=None, max_power_kw=max(kws) if kws else None, current_type="DC" if dc else ("AC" if any((c.get("powerType") or "").startswith("AC") for c in cons) else None),
                    connector_types=";".join(c.get("standard") or "" for c in cons), access_24h=tz24,
                    tariff_ids=";".join(tids) or None, capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, len(r.content))

    def fetch_tariffs(self) -> Fetched:
        r = http.get(BASE + "tariffs", params={"limit": "ALL"}, headers=HDR, timeout=180)
        rows, today = [], utc_today()
        for t in json.loads(r.content)["tariffs"]:
            comps = [(c.get("type"), _num(c.get("price"))) for el in t.get("elements") or []
                     for c in el.get("priceComponents") or []]
            pick = lambda k: next((p for ty, p in comps if ty == k), None)
            rows.append(dict(
                source=self.name, tariff_id=t.get("id"), party_id=t.get("partyId"), currency=t.get("currency"),
                price_energy_kwh=pick("ENERGY"), price_time_h=pick("TIME"),
                price_flat=pick("FLAT"), has_time_windows=any(el.get("restrictions") for el in t.get("elements") or []),
                tax_included=t.get("taxIncluded"), elements_json=json.dumps(t.get("elements"), separators=(",", ":")),
                capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, len(r.content))
