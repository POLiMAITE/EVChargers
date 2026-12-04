import json
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://data.geo.admin.ch/ch.bfe.ladestellen-elektromobilitaet/"
CURRENT = {"AC_1_PHASE": "AC", "AC_3_PHASE": "AC", "DC": "DC"}


class ChIchTankeStrom(Connector):
    name = "ch_ichtanke"
    country = "CH"
    layers = ("dynamic", "static")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def fetch_dynamic(self) -> Fetched:
        r = http.get(BASE + "status/oicp/ch.bfe.ladestellen-elektromobilitaet.json")
        d = json.loads(r.content)
        out = {}
        for g in d["EVSEStatuses"]:
            for rec in g["EVSEStatusRecord"]:
                if not rec.get("EvseID"):
                    continue
                raw = rec.get("EVSEStatus")
                out[rec["EvseID"]] = (self.normalize_status(raw), raw)
        return Fetched(out, r.status, r.latency_ms, len(r.content))

    def fetch_static(self) -> Fetched:
        r = http.get(BASE + "data/oicp/ch.bfe.ladestellen-elektromobilitaet.json", timeout=180)
        d = json.loads(r.content)
        rows, today = [], utc_today()
        for g in d["EVSEData"]:
            op = g.get("OperatorName")
            for e in g["EVSEDataRecord"]:
                try:
                    lat, lon = (float(x) for x in e["GeoCoordinates"]["Google"].split())
                except Exception:
                    lat = lon = None
                fac = (e.get("ChargingFacilities") or [{}])[0]
                try:
                    kw = float(fac.get("power"))
                except (TypeError, ValueError):
                    kw = None
                a = e.get("Address") or {}
                if not e.get("EvseID"):
                    continue
                rows.append(dict(
                    source=self.name, country="CH", station_id=e.get("ChargingStationId"), evse_id=e["EvseID"],
                    lat=lat, lon=lon, operator=op, address=a.get("Street"), postcode=a.get("PostalCode"),
                    municipality=a.get("City"), region=a.get("Region"), max_power_kw=kw,
                    current_type=CURRENT.get(fac.get("powertype")), connector_types=";".join(e.get("Plugs") or []),
                    access_24h=e.get("IsOpen24Hours"), capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, len(r.content))
