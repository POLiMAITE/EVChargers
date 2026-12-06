"""Corea del Sur: K-eco (Agencia de Medio Ambiente de Corea), API "Informacion de estaciones de carga de vehiculos electricos"
publicada en data.go.kr (dataset 15076352). Licencia KOGL tipo 1: uso libre con atribucion de la fuente.

Acceso: clave gratuita de data.go.kr en KR_API_KEY (ver docs/KOREA_SETUP.md). Estado: PREPARADO, SIN ACTIVAR (necesita clave y
una sonda real: probes/kr_probe.py).
Endpoint usado: getChargerInfo (instantanea completa con `stat` y `statUpdDt` por cargador, XML). `getChargerStatus` solo devuelve
los cargadores cuyo estado cambio en los ultimos `period` minutos (1-10), no una instantanea, y no se usa.
Los codigos de `stat` estan en mapping.yaml y deben verificarse con la sonda. El `statUpdDt` va en hora de Corea (KST, UTC+9).
Los errores de la pasarela de data.go.kr llegan con HTTP 200 y un XML de error: se tratan aqui (clave no registrada, cuota agotada).
"""
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

BASE = "https://apis.data.go.kr/B552584/EvCharger"
PAGE = 9999
PAUSE_S = float(os.getenv("KR_PAUSE_S", "0.5"))
MAX_PAGES = 200
MIN_COMPLETE = 0.995  # igual que REVE: el feed cambia mientras se pagina
KST = ZoneInfo("Asia/Seoul")
POWER_TYPE = {"급속": "DC", "완속": "AC"}  # rapido = DC, lento = AC


class RateLimited(Exception):
    status = 429


def _key() -> str:
    k = os.getenv("KR_API_KEY", "").strip()
    if not k:
        raise RuntimeError("KR_API_KEY no esta definida (clave gratuita de data.go.kr, ver docs/KOREA_SETUP.md)")
    return unquote(k) if "%" in k else k  # data.go.kr entrega la clave codificada y decodificada: la libreria codifica una sola vez


def _kst_to_utc(s):
    """'20190829121020' (hora de Corea) -> datetime UTC, o None."""
    try:
        return datetime.strptime(str(s)[:14], "%Y%m%d%H%M%S").replace(tzinfo=KST).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _text(item, tag):
    e = item.find(tag)
    return e.text.strip() if e is not None and e.text and e.text.strip() else None


def parse_page(content: bytes):
    """-> (items, total_count). Lanza ValueError / RateLimited segun el codigo de resultado de la pasarela o de la API."""
    root = ET.fromstring(content)
    err = root.findtext(".//returnReasonCode")  # errores de la pasarela de data.go.kr (HTTP 200)
    if err and err != "00":
        msg = root.findtext(".//returnAuthMsg") or root.findtext(".//errMsg") or ""
        if err == "22":
            raise RateLimited(f"cuota diaria agotada ({msg})")
        raise ValueError(f"error de la pasarela data.go.kr {err}: {msg} (30 = clave no registrada o aun no activa; 31 = caducada)")
    code = root.findtext(".//resultCode")
    if code and code != "00":
        raise ValueError(f"resultCode {code}: {root.findtext('.//resultMsg')}")
    total = root.findtext(".//totalCount")
    return root.findall(".//item"), int(total) if total else None


class KrEv(Connector):
    name = "kr_ev"
    country = "KR"
    layers = ("dynamic", "static")
    slow = True               # no entra en los ciclos por defecto: workflow propio (kr.yml) cuando haya clave
    confirm_missing = True    # feed paginado sobre datos vivos
    cooldown_on_429 = True    # cuota agotada: se espera a la hora siguiente
    max_requests_per_hour = 2
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _sweep(self):
        key, items, total, page, nbytes, ms = _key(), [], None, 1, 0, 0
        while page <= MAX_PAGES:
            r = http.get(f"{BASE}/getChargerInfo", params={"serviceKey": key, "pageNo": page, "numOfRows": PAGE}, timeout=180, retries=1)
            batch, tc = parse_page(r.content)
            nbytes += len(r.content); ms += r.latency_ms
            total = total if total is not None else tc
            items += batch
            if not batch or (total is not None and len(items) >= total):
                break
            page += 1
            time.sleep(PAUSE_S)
        if total is None:
            raise ValueError("respuesta sin totalCount: no se puede verificar que el barrido este completo")
        uniq = {(_text(i, "statId"), _text(i, "chgerId")) for i in items}
        if len(uniq) < MIN_COMPLETE * total:
            raise ValueError(f"barrido incompleto: {len(uniq)} frente a totalCount={total}")
        return items, nbytes, ms

    @staticmethod
    def _id(item):
        s, c = _text(item, "statId"), _text(item, "chgerId")
        return f"{s}-{c}" if s and c else None

    def fetch_dynamic(self) -> Fetched:
        items, nbytes, ms = self._sweep()
        out = {}
        for i in items:
            eid = self._id(i)
            if not eid:
                continue
            raw = _text(i, "stat")
            out[eid] = (self.normalize_status(raw), raw, _kst_to_utc(_text(i, "statUpdDt")))
        return Fetched(out, 200, ms, nbytes)

    def fetch_static(self) -> Fetched:
        items, nbytes, ms = self._sweep()
        rows, today = [], utc_today()
        for i in items:
            eid = self._id(i)
            if not eid:
                continue
            try:
                lat, lon = float(_text(i, "lat")), float(_text(i, "lng"))
            except (TypeError, ValueError):
                lat = lon = None
            try:
                kw = float(_text(i, "output")) if _text(i, "output") else None
            except ValueError:
                kw = None
            addr = _text(i, "addr")
            rows.append(dict(
                source=self.name, country="KR", station_id=_text(i, "statId"), evse_id=eid, lat=lat, lon=lon,
                operator=_text(i, "busiNm"), address=addr, region=_text(i, "zcode"), max_power_kw=kw,
                current_type=POWER_TYPE.get(_text(i, "powerType")), connector_types=_text(i, "chgerType"),
                capture_date=today))
        return Fetched(rows, 200, ms, nbytes)
