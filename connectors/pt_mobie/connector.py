"""Portugal: red publica MOBI.E en el Punto de Acceso Nacional (DATEX II v3, sin clave).

  catalogo  evChargingInfra  (~190 MB; se publica de madrugada)
  estado    evActualStatus   (~40 MB; incluye precios, que aun no se guardan)
Se descargan a disco y se leen en streaming. El catalogo trae datos de contacto de operadores: no se guardan.
`evse_id` = `<estacion>/<refillPoint>`: el id del punto se repite entre sitios distintos (76 casos el 22/12/2026, con estados
diferentes), asi que solo es unico junto al de la estacion. Licencia sin confirmar (los datos no se publican en la web).
"""
import tempfile
from pathlib import Path

from connectors.at_econtrol.connector import DC_TYPES, _coords, _kids, _path, _records, _text, _value
from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://pgm.mobie.pt/integration/nap/"
MAX_BYTES = 600_000_000


def parse_table(path, today):
    rows = []
    for site in _records(path, "energyInfrastructureSite"):
        address = _path(site, "locationReference", "_locationReferenceExtension", "facilityLocation", "address")
        lines = {_text(a, "type"): _value(a, "text") for a in (_kids(address, "addressLine") if address is not None else [])}
        lat, lon = _coords(site)
        if lat is None:  # en Portugal las coordenadas van en pointByCoordinates
            point = _path(site, "locationReference", "pointByCoordinates", "pointCoordinates")
            try:
                lat, lon = float(_text(point, "latitude")), float(_text(point, "longitude"))
            except (TypeError, ValueError):
                lat, lon = None, None
        for st in _kids(site, "energyInfrastructureStation"):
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
                    source="pt_mobie", country="PT", station_id=st.get("id"), evse_id=f"{st.get('id')}/{rp.get('id')}", lat=lat, lon=lon,
                    operator=_value(site, "operator", "name"), address=lines.get("street"),
                    postcode=_text(address, "postcode") if address is not None else None,
                    municipality=_value(address, "city") if address is not None else None, region=None, max_power_kw=kw,
                    current_type=("DC" if dc else "AC") if types else None, connector_types=";".join(types) or None,
                    access_24h=None, tariff_ids=None, capture_date=today))
    return rows


def parse_status(path):
    """(evse_id, status_raw, None): la fuente no da instante por punto."""
    for station in _records(path, "energyInfrastructureStationStatus"):
        sref = _path(station, "reference")
        sid = sref.get("id") if sref is not None else None
        for rp in _kids(station, "refillPointStatus"):
            ref = _path(rp, "reference")
            pid = ref.get("id") if ref is not None else None
            if sid and pid:
                yield f"{sid}/{pid}", _text(rp, "status"), None


class PtMobie(Connector):
    name = "pt_mobie"
    country = "PT"
    layers = ("static", "dynamic")
    slow = True  # descargas grandes: workflow propio (pt.yml)
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _download(self, publication, dest):
        return http.stream_to_file(BASE + publication, dest, max_bytes=MAX_BYTES, headers={"Accept": "application/xml"})

    def fetch_static(self) -> Fetched:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "table.xml"
            r = self._download("evChargingInfra", dest)
            rows = parse_table(dest, utc_today())
        return Fetched(rows, r.status, r.latency_ms, r.nbytes)

    def fetch_dynamic(self) -> Fetched:
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "status.xml"
            r = self._download("evActualStatus", dest)
            data = {eid: (self.normalize_status(raw), str(raw), ts) for eid, raw, ts in parse_status(dest)}
        return Fetched(data, r.status, r.latency_ms, r.nbytes)
