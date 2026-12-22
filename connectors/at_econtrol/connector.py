"""Austria: Ladestellenverzeichnis de E-Control (DATEX II v3.5 nacional). Atribucion obligatoria: "Datenquelle: E-Control".

Dos publicaciones XML con clave personal (cabeceras `Apikey` y `Referer`, la web registrada):
  catalogo  energy-infrastructure-table-publication  (~230 MB)
  estado    energy-infrastructure-status-publication (~90 MB, incluye precios, que aun no se guardan)
Se descargan a disco y se leen en streaming. El catalogo trae datos de contacto de operadores (telefono, correo): no se guardan.
`evse_id` = id del `refillPoint` tal cual lo publica la fuente; los ids de estado casan con el catalogo.
"""
import os
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://api.e-control.at/charge/1.0/datex2/v3.5/"
REFERER = "https://polimaite.github.io/EVChargers/"
MAX_BYTES = 600_000_000
DC_TYPES = ("combo", "chademo")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _kids(e, name):
    return [c for c in e if _local(c.tag) == name]


def _path(e, *names):
    for n in names:
        if e is None:
            return None
        e = next(iter(_kids(e, n)), None)
    return e


def _text(e, *names):
    x = _path(e, *names)
    return (x.text or "").strip() or None if x is not None else None


def _value(e, *names):
    return _text(e, *names, "values", "value")


def _coords(e):
    c = _path(e, "locationReference", "coordinatesForDisplay")
    try:
        return float(_text(c, "latitude")), float(_text(c, "longitude"))
    except (TypeError, ValueError):
        return None, None


def _records(path, name):
    """Recorre el XML en streaming y libera cada elemento `name` ya procesado."""
    stack = []
    for ev, e in ET.iterparse(path, events=("start", "end")):
        if ev == "start":
            stack.append(e)
            continue
        stack.pop()
        if _local(e.tag) == name:
            yield e
            if stack:
                stack[-1].remove(e)


def parse_table(path, today):
    rows = []
    for site in _records(path, "energyInfrastructureSite"):
        address = _path(site, "locationReference", "_locationReferenceExtension", "facilityLocation", "address")
        lines = {_text(a, "type"): _value(a, "text") for a in (_kids(address, "addressLine") if address is not None else [])}
        street = " ".join(x for x in (lines.get("street"), lines.get("houseNumber")) if x) or None
        slat, slon = _coords(site)
        for st in _kids(site, "energyInfrastructureStation"):
            lat, lon = _coords(st)
            for rp in _kids(st, "refillPoint"):
                types, kw = [], None
                for c in _kids(rp, "connector"):
                    t = _text(c, "connectorType")
                    if t and t not in types:
                        types.append(t)
                    try:
                        p = round(float(_text(c, "maxPowerAtSocket")) / 1000, 2)
                        kw = p if kw is None else max(kw, p)
                    except (TypeError, ValueError):
                        pass
                dc = any(d in t.lower() for t in types for d in DC_TYPES)
                rows.append(dict(
                    source="at_econtrol", country="AT", station_id=st.get("id"), evse_id=rp.get("id"),
                    lat=lat if lat is not None else slat, lon=lon if lon is not None else slon,
                    operator=_value(site, "operator", "name"), address=street,
                    postcode=_text(address, "postcode") if address is not None else None,
                    municipality=_value(address, "city") if address is not None else None, region=None, max_power_kw=kw,
                    current_type=("DC" if dc else "AC") if types else None, connector_types=";".join(types) or None,
                    access_24h=None, tariff_ids=None, capture_date=today))
    return rows


def parse_status(path):
    """(evse_id, status_raw, instante de la fuente o None)."""
    for rp in _records(path, "refillPointStatus"):
        ref = _path(rp, "reference")
        eid = ref.get("id") if ref is not None else None
        if not eid:
            continue
        try:
            ts = datetime.fromisoformat(_text(rp, "lastUpdated").replace("Z", "+00:00"))
            ts = ts.astimezone(timezone.utc).replace(microsecond=0) if ts.tzinfo else None
        except (AttributeError, ValueError):
            ts = None
        yield eid, _text(rp, "status"), ts


class AtEControl(Connector):
    name = "at_econtrol"
    country = "AT"
    layers = ("static", "dynamic")
    slow = True  # descargas grandes: workflow propio (at.yml)
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _download(self, publication, dest):
        key = os.getenv("AT_ECONTROL_API_KEY", "").strip()
        if not key:
            raise RuntimeError("falta AT_ECONTROL_API_KEY")
        return http.stream_to_file(BASE + publication, dest, max_bytes=MAX_BYTES,
                                   headers={"Apikey": key, "Referer": REFERER, "Accept": "application/xml"})

    def fetch_static(self) -> Fetched:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "table.xml"
            r = self._download("energy-infrastructure-table-publication", dest)
            rows = parse_table(dest, utc_today())
        return Fetched(rows, r.status, r.latency_ms, r.nbytes)

    def fetch_dynamic(self) -> Fetched:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "status.xml"
            r = self._download("energy-infrastructure-status-publication", dest)
            data = {eid: (self.normalize_status(raw), str(raw), ts) for eid, raw, ts in parse_status(dest)}
        return Fetched(data, r.status, r.latency_ms, r.nbytes)
