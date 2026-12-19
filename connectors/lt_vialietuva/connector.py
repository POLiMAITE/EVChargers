"""Lituania: Via Lietuva / NAP, DATEX II v3 abierto (sin registro).

LIMITACION: los estados (EnergyInfrastructureStatusPublication) vienen por estacion y por indice de "ranura", y el
numero de ranuras NO coincide con los conectores/refillPoints de la tabla estatica en ~45 % de las estaciones
(verificado 2026-12-04). Por eso la unidad de conteo es la ranura de estado: evse_id = "<estacion>#<id de ranura>".
La posicion, el operador y la potencia se toman a nivel de estacion.
"""
import io
import xml.etree.ElementTree as ET
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://ev.vialietuva.lt/publicdata/"


def _l(e):
    return e.tag.rsplit("}", 1)[-1]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _statuses(content: bytes):
    """{station_id: [(slot_id, status_raw)]}"""
    out = {}
    for _, e in ET.iterparse(io.BytesIO(content), events=("end",)):
        if _l(e) == "energyInfrastructureStationStatus":
            slots = []
            for r in e:
                if _l(r) == "refillPointStatus":
                    st = next((c.text for c in r if _l(c) == "status"), None)
                    slots.append((r.get("id") or f"n{len(slots)}", st))  # sin id: indice posicional (antes todos colapsaban en "#None")
            out[e.get("id")] = slots
            e.clear()
    return out


class LtViaLietuva(Connector):
    name = "lt_vialietuva"
    country = "LT"
    layers = ("dynamic", "static")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def fetch_dynamic(self) -> Fetched:
        r = http.get(BASE + "EnergyInfrastructureStatusPublication")
        out = {}
        for sid, slots in _statuses(r.content).items():
            for slot, raw in slots:
                out[f"{sid}#{slot}"] = (self.normalize_status(raw), raw)
        return Fetched(out, r.status, r.latency_ms, len(r.content))

    def fetch_static(self) -> Fetched:
        rs = http.get(BASE + "EnergyInfrastructureStatusPublication")
        slots = _statuses(rs.content)
        r = http.get(BASE + "EnergyInfrastructureTablePublication", timeout=300)
        rows, today = [], utc_today()
        for _, e in ET.iterparse(io.BytesIO(r.content), events=("end",)):
            if _l(e) != "energyInfrastructureStation":
                continue
            sid = e.get("id")
            lat = lon = op = None
            kws, types = [], []
            for node in e.iter():
                t = _l(node)
                if t == "latitude" and lat is None:
                    lat = _f(node.text)
                elif t == "longitude" and lon is None:
                    lon = _f(node.text)
                elif t == "energyProvider":
                    op = next((v.text for v in node.iter() if _l(v) == "value"), None)
                elif t == "maxPowerAtSocket":
                    try:
                        kws.append(float(node.text))  # ya en kW en este feed
                    except (TypeError, ValueError):
                        pass
                elif t == "connectorType":
                    types.append(node.text or "")
            for slot, _raw in slots.get(sid, []):
                rows.append(dict(
                    source=self.name, country="LT", station_id=sid, evse_id=f"{sid}#{slot}", lat=lat, lon=lon,
                    operator=op, address=None, postcode=None, municipality=None, region=None,
                    max_power_kw=max(kws) if kws else None, current_type=None,
                    connector_types=";".join(sorted(set(types))), access_24h=None, tariff_ids=None, capture_date=today))
            e.clear()
        return Fetched(rows, r.status, r.latency_ms, len(r.content) + len(rs.content))
