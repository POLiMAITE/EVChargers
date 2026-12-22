"""Polonia: registro nacional EIPA (UDT), ficheros JSON de exportacion de lector. https://eipa.udt.gov.pl/reader/docs

La clave de exportacion va EN LA RUTA de la URL: ningun error de este modulo incluye la URL. Hay un limite de descargas por hora (no
publicado): sin reintentos y, ante un 429, se espera a la hora siguiente. La pagina no declara licencia: los datos se guardan en el
dataset privado y NO se publican en la web hasta aclararlo.
Estado por punto: `availability` (1 disponible / 0 no disponible) y `status` (1 libre / 0 ocupado); `status_raw` = "availability|status".
`ts` es el instante declarado por la fuente y puede ser de hace meses. De operadores solo se guarda el nombre (no correo ni telefono).
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://eipa.udt.gov.pl/reader/export-data/"


class EipaError(Exception):
    def __init__(self, resource, error):
        self.status = getattr(error, "status", None) or getattr(getattr(error, "response", None), "status_code", None)
        super().__init__(f"EIPA {resource}: {type(error).__name__}" + (f" HTTP {self.status}" if self.status else ""))


def _ts(x):
    try:
        t = datetime.fromisoformat(str(x).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.astimezone(timezone.utc).replace(microsecond=0) if t.tzinfo else None


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def names(dictionary, table) -> dict:
    """{id: nombre} de una tabla de dictionary.json."""
    rows = (dictionary or {}).get(table) or []
    if isinstance(rows, dict):
        rows = [{"id": k, "name": v} for k, v in rows.items()]
    out = {}
    for r in rows:
        label = next((r[k] for k in ("name", "description") if isinstance(r.get(k), str)), None)
        if "id" in r and label:
            out[str(r["id"])] = label
    return out


def static_rows(points, stations, pools, operators, dictionary, today):
    stations, pools = {s["id"]: s for s in stations}, {p["id"]: p for p in pools}
    operators = {o["id"]: o.get("short_name") or o.get("name") for o in operators}
    modes, ifaces = names(dictionary, "charging_mode"), names(dictionary, "connector_interface")
    rows = []
    for p in points:
        st = stations.get(p.get("station_id"))
        if not st or st.get("type") != "E":
            continue
        pool = pools.get(st.get("pool_id")) or {}
        lat, lon = _num(st.get("latitude")), _num(st.get("longitude"))
        if lat is None or lon is None:
            lat, lon = _num(pool.get("latitude")), _num(pool.get("longitude"))
        solutions, connectors = p.get("charging_solutions") or [], p.get("connectors") or []
        powers = [v for v in (_num(x.get("power")) for x in [*solutions, *connectors]) if v is not None]
        mode_names = [modes.get(str(s.get("mode")), "") for s in solutions]
        types = []
        for c in connectors:
            for i in c.get("interfaces") or []:
                label = ifaces.get(str(i), str(i))
                if label not in types:
                    types.append(label)
        rows.append(dict(
            source="pl_eipa", country="PL", station_id=str(st["id"]), evse_id=f"PL-EIPA-{p['id']}", lat=lat, lon=lon,
            operator=pool.get("operator_name") or operators.get(pool.get("operator_id")),
            address=" ".join(str(x) for x in (pool.get("street"), pool.get("house_number")) if x) or None,
            postcode=pool.get("postal_code"), municipality=pool.get("city"),
            region=(st.get("location") or {}).get("province"), max_power_kw=max(powers) if powers else None,
            current_type=("DC" if any("DC" in m for m in mode_names) else "AC") if any(mode_names) else None,
            connector_types=";".join(types) or None, access_24h=None, tariff_ids=None, capture_date=today))
    return rows


class PlEipa(Connector):
    name = "pl_eipa"
    country = "PL"
    layers = ("static", "dynamic")
    slow = True  # limite de descargas por hora: workflow propio (pl.yml)
    cooldown_on_429 = True
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _get(self, resource):
        key = os.getenv("PL_EIPA_TOKEN", "").strip()
        if not key:
            raise RuntimeError("falta PL_EIPA_TOKEN")
        try:
            r = http.get(f"{BASE}{resource}/{key}", timeout=180, retries=1)
            body = json.loads(r.content)
        except Exception as e:  # el texto original puede llevar la URL con la clave
            raise EipaError(resource, e) from None
        data = body.get("data") if isinstance(body, dict) else None
        if data is None and resource == "dictionary" and isinstance(body, dict):
            data = body  # dictionary.json trae las tablas en la raiz, sin "data"
        if not isinstance(data, (list, dict)):
            raise ValueError(f"EIPA {resource}: respuesta sin 'data'")
        return r, data

    def fetch_static(self) -> Fetched:
        got = {name: self._get(name) for name in ("point", "station", "pool", "operator", "dictionary")}
        rows = static_rows(*(got[n][1] for n in ("point", "station", "pool", "operator", "dictionary")), utc_today())
        return Fetched(rows, got["point"][0].status, sum(r.latency_ms for r, _ in got.values()),
                       sum(len(r.content) for r, _ in got.values()))

    def fetch_dynamic(self) -> Fetched:
        r, rows = self._get("dynamic")
        data = {}
        for x in rows:
            if x.get("point_id") is None:
                continue
            s = x.get("status") or {}
            raw = f"{s.get('availability')}|{s.get('status')}" if s else ""
            data[f"PL-EIPA-{x['point_id']}"] = (self.normalize_status(raw), raw, _ts(s.get("ts")))
        return Fetched(data, r.status, r.latency_ms, len(r.content))
