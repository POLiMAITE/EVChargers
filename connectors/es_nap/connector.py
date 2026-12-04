"""NAP Espana (DGT/MITERD), DATEX II v3. Solo estatico (sin estado ni precios en este feed, verificado 2026-12-04)."""
import io
import re
import xml.etree.ElementTree as ET

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

URL = "https://nap.dgt.es/datex2/v3/miterd/EnergyInfrastructureTablePublication/electrolineras.xml"
NS = {"egi": "http://datex2.eu/schema/3/energyInfrastructure", "fac": "http://datex2.eu/schema/3/facilities",
      "loc": "http://datex2.eu/schema/3/locationReferencing", "locx": "http://datex2.eu/schema/3/locationExtension",
      "com": "http://datex2.eu/schema/3/common"}


def _val(el):
    v = el.find(".//com:value", NS) if el is not None else None
    return v.text.strip() if v is not None and v.text else None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _local(tag): return tag.rsplit("}", 1)[-1]


class EsNap(Connector):
    name = "es_nap"
    country = "ES"
    layers = ("static",)

    def fetch_static(self) -> Fetched:
        r = http.get(URL, timeout=300)
        rows, today = [], utc_today()
        for _, site in ET.iterparse(io.BytesIO(r.content), events=("end",)):
            if _local(site.tag) != "energyInfrastructureSite":
                continue
            lat = site.findtext(".//loc:latitude", namespaces=NS)
            lon = site.findtext(".//loc:longitude", namespaces=NS)
            lines = {}
            for al in site.findall(".//locx:addressLine", NS):
                t = _val(al)
                if t and ":" in t:
                    k, v = t.split(":", 1)
                    lines[k.strip()] = v.strip()
            op = _val(site.find("fac:operator/fac:name", NS))
            hours = site.findtext("fac:operatingHours/fac:label", namespaces=NS) or ""
            h24 = bool(re.search(r"24\s*horas|24h", hours, re.I)) or hours.count("00:00 - 23:59") >= 7
            for st in site.findall("egi:energyInfrastructureStation", NS):
                for rp in st.findall("egi:refillPoint", NS):
                    cons = rp.findall("egi:connector", NS)
                    kws = []
                    for c in cons:
                        try:
                            kws.append(float(c.findtext("egi:maxPowerAtSocket", namespaces=NS)) / 1000)
                        except (TypeError, ValueError):
                            pass
                    modes = {c.findtext("egi:chargingMode", namespaces=NS) or "" for c in cons}
                    cur = "DC" if any("DC" in m for m in modes) else ("AC" if modes else None)
                    rows.append(dict(
                        source=self.name, country="ES", station_id=site.get("id"),
                        evse_id=_val(rp.find("fac:name", NS)) or rp.get("id"),
                        lat=_f(lat), lon=_f(lon), operator=op,
                        address=lines.get("Dirección"), postcode=site.findtext(".//locx:postcode", namespaces=NS),
                        municipality=lines.get("Municipio"), region=lines.get("Comunidad Autónoma"),
                        max_power_kw=max(kws) if kws else None, current_type=cur,
                        connector_types=";".join(c.findtext("egi:connectorType", namespaces=NS) or "" for c in cons),
                        access_24h=h24, capture_date=today))
            site.clear()
        return Fetched(rows, r.status, r.latency_ms, len(r.content))
