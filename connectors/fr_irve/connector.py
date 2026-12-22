"""Francia: IRVE (Licence Ouverte 2.0), publicada por transport.data.gouv.fr.

Dos ficheros CSV abiertos, sin clave:
  estatico  consolidacion nacional de puntos de recarga (~130 MB, se descarga en streaming). Sustituye a la base antigua de
            data.gouv.fr, que deja de actualizarse el 2027-01-01.
  dinamico  consolidacion del estado declarado por los operadores (~10 MB). Solo parte del catalogo tiene estado.
El dinamico puede traer varias filas por punto (una por productor): vale la de `horodatage` mas reciente. La frescura es muy
desigual (hay filas de anos atras), asi que un estado de hace mas de STALE_AFTER se normaliza a UNKNOWN; `status_raw` conserva
siempre lo declarado. No distingue "cargando": solo libre / ocupado / reservado.
"""
import csv
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.schemas import STATUS
from core.util import utc_today

STATIC_URL = "https://transport.data.gouv.fr/resources/84013/download"
DYNAMIC_URL = "https://transport.data.gouv.fr/resources/84098/download"
MAX_BYTES = 500_000_000
STALE_AFTER = timedelta(days=7)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _ts(x):
    """(instante UTC para comparar, instante declarado con huso o None). Sin huso no se guarda como dato de la fuente."""
    try:
        t = datetime.fromisoformat(str(x).strip().replace("Z", "+00:00"))
    except ValueError:
        return None, None
    if t.tzinfo is None:
        return t.replace(tzinfo=timezone.utc), None
    t = t.astimezone(timezone.utc)
    return t, t.replace(microsecond=0)


def _static_row(rec, today):
    lon, lat = _f(rec.get("consolidated_longitude")), _f(rec.get("consolidated_latitude"))
    if lon is None or lat is None:
        try:
            lon, lat = (_f(v) for v in json.loads(rec["coordonneesXY"]))
        except Exception:
            lon = lat = None
    types = [n.replace("prise_type_", "") for n in
             ("prise_type_ef", "prise_type_2", "prise_type_combo_ccs", "prise_type_chademo", "prise_type_autre")
             if str(rec.get(n)).lower() == "true"]
    hours = rec.get("horaires") or ""
    return dict(
        source="fr_irve", country="FR", station_id=rec.get("id_station_itinerance"),
        evse_id=rec.get("id_pdc_itinerance"), lat=lat, lon=lon, operator=rec.get("nom_operateur"),
        address=rec.get("adresse_station"), postcode=None, municipality=rec.get("code_insee_commune"),
        region=None, max_power_kw=_f(rec.get("puissance_nominale")),
        current_type=("DC" if {"combo_ccs", "chademo"} & set(types) else ("AC" if types else None)),
        connector_types=";".join(types), access_24h=hours.startswith("Mo-Su 00:00-24:00") or hours.strip() == "24/7",
        capture_date=today)


class FrIrve(Connector):
    name = "fr_irve"
    country = "FR"
    layers = ("static", "dynamic")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def fetch_static(self) -> Fetched:
        csv.field_size_limit(10_000_000)
        today = utc_today()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "irve.csv"
            r = http.stream_to_file(STATIC_URL, dest, max_bytes=MAX_BYTES)
            with open(dest, encoding="utf-8-sig", errors="replace", newline="") as f:
                reader = csv.DictReader(f)
                if "id_pdc_itinerance" not in (reader.fieldnames or ()):
                    raise ValueError("falta la columna id_pdc_itinerance: el formato del CSV ha cambiado")
                rows = [_static_row(rec, today) for rec in reader if rec.get("id_pdc_itinerance")]
        return Fetched(rows, r.status, r.latency_ms, r.nbytes)

    def fetch_dynamic(self, now: datetime | None = None) -> Fetched:
        r = http.get(DYNAMIC_URL, timeout=180)
        lines = r.content.decode("utf-8-sig", "replace").splitlines()
        reader = csv.DictReader(lines)
        if not {"id_pdc_itinerance", "etat_pdc", "occupation_pdc", "horodatage"} <= set(reader.fieldnames or ()):
            raise ValueError("faltan columnas en el CSV dinamico: el formato ha cambiado")
        best = {}
        for rec in reader:
            eid = (rec.get("id_pdc_itinerance") or "").strip()
            if not eid:
                continue
            t, src = _ts(rec.get("horodatage"))
            raw = f"{(rec.get('etat_pdc') or '').strip()}|{(rec.get('occupation_pdc') or '').strip()}"
            old = best.get(eid)
            if old is None or (t is not None and (old[0] is None or t > old[0])):
                best[eid] = (t, raw, src)
        limit = (now or datetime.now(timezone.utc)) - STALE_AFTER
        data = {eid: (STATUS["UNKNOWN"] if t is None or t < limit else self.normalize_status(raw), raw, src)
                for eid, (t, raw, src) in best.items()}
        stale = sum(1 for t, _, _ in best.values() if t is None or t < limit)
        return Fetched(data, r.status, r.latency_ms, len(r.content), {"stale": stale})
