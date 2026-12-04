import csv
import io
import json

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

URL = "https://www.data.gouv.fr/fr/datasets/r/eb76d20a-8501-400e-b336-d85724de5435"


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class FrIrve(Connector):
    name = "fr_irve"
    country = "FR"
    layers = ("static",)

    def fetch_static(self) -> Fetched:
        r = http.get(URL, timeout=240)
        rows, today = [], utc_today()
        for rec in csv.DictReader(io.StringIO(r.content.decode("utf-8", "replace"))):
            try:
                lon, lat = json.loads(rec["coordonneesXY"])
            except Exception:
                lon = lat = None
            types = [n.replace("prise_type_", "") for n in
                     ("prise_type_ef", "prise_type_2", "prise_type_combo_ccs", "prise_type_chademo", "prise_type_autre")
                     if str(rec.get(n)).lower() == "true"]
            kw = _f(rec.get("puissance_nominale"))
            rows.append(dict(
                source=self.name, country="FR", station_id=rec.get("id_station_itinerance"),
                evse_id=rec.get("id_pdc_itinerance"), lat=_f(lat), lon=_f(lon), operator=rec.get("nom_operateur"),
                address=rec.get("adresse_station"), postcode=None, municipality=rec.get("code_insee_commune"),
                region=None, max_power_kw=kw, current_type=("DC" if {"combo_ccs", "chademo"} & set(types) else ("AC" if types else None)),
                connector_types=";".join(types), access_24h=(rec.get("horaires") or "").startswith("Mo-Su 00:00-24:00"),
                capture_date=today))
        return Fetched(rows, r.status, r.latency_ms, len(r.content))
