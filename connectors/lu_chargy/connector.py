"""Luxemburgo: puntos publicos de la red Chargy (data.public.lu, CC0). Solo la red Chargy: no es todo el pais.

El portal publica un KML en vivo cuya URL lleva una clave publica de acceso en la query. La URL se descubre en cada ejecucion a
traves de la API del portal (no se guarda en el repositorio ni en los registros). Cada Placemark es un emplazamiento; en
ExtendedData hay un `chargingdevice` (JSON) por estacion, con sus conectores y el estado de cada uno. Cada conector es un punto
de carga (EVSE). El mismo fichero sirve para catalogo y estado.
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

DATASET = "https://data.public.lu/api/1/datasets/bornes-de-chargement-publiques-pour-voitures-electriques/"


def _kml_url() -> str:
    meta = json.loads(http.get(DATASET, timeout=60).content)
    for r in meta.get("resources", []):
        if str(r.get("format", "")).lower() == "kml":
            return r["url"]
    raise RuntimeError("el conjunto de datos de Chargy no lista ningun recurso KML")


def parse(content: bytes):
    """[(conector, dispositivo, direccion, lat, lon)] de todos los conectores del KML."""
    root = ET.fromstring(content)
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    out = []
    for pm in root.iter(ns + "Placemark"):
        coords = (pm.findtext(f"{ns}Point/{ns}coordinates") or "").strip().split(",")
        try:
            lon, lat = float(coords[0]), float(coords[1])
        except (ValueError, IndexError):
            lon = lat = None
        address = (pm.findtext(ns + "address") or "").strip() or None
        for data in pm.iter(ns + "Data"):
            if data.get("name") != "chargingdevice":
                continue
            try:
                dev = json.loads(data.findtext(ns + "value") or "")
                out += [(c, dev, address, lat, lon) for c in dev["connectors"] if c.get("id") is not None]
            except (ValueError, KeyError, TypeError, AttributeError):
                continue  # un dispositivo mal formado no debe tirar el resto
    return out


class LuChargy(Connector):
    name = "lu_chargy"
    country = "LU"
    layers = ("static", "dynamic")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _fetch(self):
        r = http.get(_kml_url(), timeout=120)
        return r, parse(r.content)

    def fetch_static(self) -> Fetched:
        r, items = self._fetch()
        today = utc_today()
        rows = []
        for c, dev, address, lat, lon in items:
            try:
                kw = round(float(c.get("maxchspeed")), 2)
            except (TypeError, ValueError):
                kw = None
            rows.append(dict(source=self.name, country="LU", station_id=str(dev.get("id")), evse_id=f"LU-CHARGY-{c['id']}",
                             lat=lat, lon=lon, operator="Chargy", address=address, postcode=None, municipality=None,
                             region=None, max_power_kw=kw, current_type=None, connector_types=None, access_24h=None,
                             tariff_ids=None, capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, len(r.content))

    def fetch_dynamic(self) -> Fetched:
        r, items = self._fetch()
        data = {f"LU-CHARGY-{c['id']}": (self.normalize_status(c.get("description")), str(c.get("description")))
                for c, *_ in items}
        return Fetched(data, r.status, r.latency_ms, len(r.content))
