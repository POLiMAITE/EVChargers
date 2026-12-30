"""Alemania: MobiData BW (NVBW) OCPDB, OCPI 2.2 abierto, agregador de feeds con estado en tiempo real.

La API tiene un limite de uso estricto y sin documentar (429, mas frecuente entre las 9 y las 17 h UTC) y 112k ubicaciones, la mayoria del
registro de la Bundesnetzagentur SIN estado en vivo. Por eso solo se piden las fuentes con tiempo real (LIVE_SOURCES), con pausas, cada 3 horas
(workflow propio). Se excluye opendata_swiss (duplica CH).

Estado, dos modos (desde 2026-12-29; antes todos los barridos eran completos, ~135 peticiones, y de dia no cabian en el plazo):
- COMPLETO: /locations fuente a fuente, limit=400. Una vez al dia, de madrugada (FULL_HOURS). Es el unico que detecta puntos retirados.
- CAMBIOS: /evses?modified_since=<inicio del ultimo barrido guardado>, limit=1000, aplicado sobre el ultimo estado guardado. `modified_at` lo pone
  OCPDB al modificar el registro, no el operador, asi que un aviso que llega tarde tambien entra.
Sin un barrido completo en MAX_FULL_AGE no se aceptan mas cambios sueltos: el estado heredado no puede vivir indefinidamente sin comprobarse.

Licencias de las fuentes: CC0 / CC BY 4.0 (algunas sin licencia declarada): atribuir a MobiData BW y a cada operador.
"""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from connectors.base import Fetched
from connectors.ocpi_common import OcpiConnector
from core import cdc, http

ROOT = "https://api.mobidata-bw.de/ocpdb/api/public/ocpi/2.2/"
LIVE_SOURCES = ("datex2_chargecloud", "datex2_e_clearing_net", "datex2_ecomovement", "datex2_enbw", "datex2_eulektro",
                "datex2_ewe", "datex2_inergia", "datex2_midorion", "datex2_smatrics", "datex2_taubert",
                "datex2_tesla", "datex2_wirelane", "eaaze_pbw", "ochp_albwerk")
PAGE = 400        # /locations (cada ubicacion trae todos sus puntos: ~1,8 MB por pagina)
EVSE_PAGE = 1000  # /evses: maximo de la API (~0,7 MB por pagina)
PAUSE_S = 8.0  # medido: con pausas cortas la API devuelve 429 (ventana de uso muy estricta, respuestas de 3-11 s)
RETRY_429 = 8   # reintentos por pagina ante 429, con espera creciente (30 s, 60 s...)
RETRY_TRANSIENT = 3  # reintentos por pagina ante 5xx o errores de red/timeout
MAX_PAGES_PER_SOURCE = 200  # tope de seguridad (80k ubicaciones por fuente; 200k puntos en /evses)
DEADLINE_S = 100 * 60  # plazo del catalogo (static-slow.yml: 120 min). GitHub mata el job SIN registrar nada (2026-12-22); fallar antes deja ok=False en ingestion_runs
LIVE_DEADLINE_S = 150 * 60  # plazo de una captura de estado (dynamic-slow.yml: 175 min, cadencia 180). El peor dia medido (2026-12-28) la API sirvio 1 pagina cada 97 s: caben ~92
FULL_DEADLINE_S = 100 * 60  # plazo del barrido completo cuando, si no llega, aun se pueden pedir solo los cambios (de madrugada tarda 26-85 min; los cambios, ~20-50)
FULL_HOURS = range(0, 6)  # horas UTC del barrido completo diario
MAX_FULL_AGE = timedelta(hours=48)
OVERLAP = timedelta(minutes=10)  # margen por diferencias de reloj; repetir un punto no crea eventos
MIN_COMPLETE = 0.995
SYNC_KEY = "state/de_mobidata_sync.json"  # {"since": inicio del ultimo barrido guardado, "full": inicio del ultimo completo guardado}
DUPS_KEY = "state/de_mobidata_dups.json"  # {evse_id publicado por varias fuentes: uid del registro que vale}


class DeMobidata(OcpiConnector):
    name = "de_mobidata"
    country = "DE"
    layers = ("dynamic", "static")
    confirm_missing = True
    slow = True  # cadencia propia (3 h dinamico, semanal estatico): fuera de los ciclos por defecto
    mapping_file = Path(__file__).parent.parent / "nl_ndw" / "mapping.yaml"  # vocabulario OCPI

    def _request(self, path, params):
        """Un solo nivel de reintento (este bucle; http.get con retries=1). 429: espera larga y respeta Retry-After.
        5xx y errores de red/timeout: hasta RETRY_TRANSIENT reintentos con espera corta (antes los hacia tenacity)."""
        n429 = nerr = 0
        while True:
            try:
                return http.get(ROOT + path, params=params, headers={"Accept-Encoding": "gzip"}, timeout=120, retries=1)
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if code == 429 and n429 < RETRY_429:
                    ra = e.response.headers.get("retry-after", "")
                    time.sleep(min(300, int(ra)) if ra.isdigit() else 30 * (n429 + 1))  # respeta Retry-After si existe
                    n429 += 1
                elif code >= 500 and nerr < RETRY_TRANSIENT:
                    nerr += 1
                    time.sleep(5 * nerr)
                else:
                    raise
            except httpx.TransportError:
                if nerr >= RETRY_TRANSIENT:
                    raise
                nerr += 1
                time.sleep(5 * nerr)

    def _page(self, uid, offset):
        return self._request("locations", {"source_uid": uid, "limit": PAGE, "offset": offset})

    # --- barrido completo ---
    def _load(self, kind, deadline=None):
        deadline = deadline or DEADLINE_S
        items, total_bytes, lat, last = [], 0, 0, None
        start = time.monotonic()
        for uid in LIVE_SOURCES:
            before = len(items)
            offset = 0
            for _ in range(MAX_PAGES_PER_SOURCE):
                if time.monotonic() - start > deadline:
                    raise TimeoutError(f"barrido de Alemania por encima de {deadline // 60} min (fuente {uid}, {len(items)} ubicaciones): se aborta sin escribir datos parciales")
                r = self._page(uid, offset)
                doc = json.loads(r.content)
                items += doc.get("items") or []
                total_bytes += len(r.content)
                lat += r.latency_ms
                last = r
                nxt = doc.get("next_offset")
                if not nxt or nxt <= offset or not doc.get("items"):
                    break
                offset = nxt
                time.sleep(PAUSE_S)
            print(f"[de_mobidata] {uid}: {len(items) - before} ubicaciones ({time.monotonic() - start:.0f} s acumulados)", flush=True)
            time.sleep(PAUSE_S)
        last.content = b"x" * total_bytes  # el llamador solo usa len(content): bytes totales descargados
        last.latency_ms = lat
        return items, last

    def _full(self, now, deadline) -> Fetched:
        doc, r = self._load("dynamic", deadline)
        out, winner, dups = {}, {}, set()
        for loc in self._locations(doc):
            for e in loc.get("evses") or []:
                eid = e.get("evse_id") or e.get("uid")
                if not eid:
                    continue
                if winner.get(eid, e.get("uid")) != e.get("uid"):
                    dups.add(eid)
                out[eid], winner[eid] = (self.normalize_status(e.get("status")), e.get("status")), e.get("uid")  # duplicados: vale el ultimo, como siempre
        state = {SYNC_KEY: _dump({"since": now.isoformat(), "full": now.isoformat()}),
                 DUPS_KEY: _dump({k: winner[k] for k in sorted(dups)})}
        return Fetched(out, r.status, r.latency_ms, self._nb(r), {"delta": False}, state)

    # --- solo cambios ---
    def _changes(self, since, deadline_at):
        """Puntos modificados en OCPDB desde `since`. /evses va ordenado por id y, con `since` fijo, el conjunto solo crece mientras se pagina:
        puede repetir un punto, pero no saltarselo."""
        params = {"source_uids": ",".join(LIVE_SOURCES), "modified_since": since.strftime("%Y-%m-%dT%H:%M:%SZ"), "limit": EVSE_PAGE}
        rows, offset, nbytes, lat, expected, start = {}, 0, 0, 0, None, time.monotonic()
        for _ in range(MAX_PAGES_PER_SOURCE):
            if time.monotonic() > deadline_at:
                raise TimeoutError(f"cambios de Alemania fuera de plazo ({len(rows)} de {expected} puntos): se aborta sin escribir datos parciales")
            r = self._request("evses", {**params, "offset": offset})
            doc = json.loads(r.content)
            nbytes += len(r.content)
            lat += r.latency_ms
            expected = doc.get("total_count") if expected is None else expected
            for e in doc.get("items") or []:
                rows[e.get("uid")] = e
            nxt = doc.get("next_offset")
            if not nxt or nxt <= offset or not doc.get("items"):
                break
            offset = nxt
            time.sleep(PAUSE_S)
        else:
            raise ValueError(f"cambios de Alemania: mas de {MAX_PAGES_PER_SOURCE} paginas")
        if not rows:  # en 10 min o mas siempre hay cambios: cero significa que el filtro ha dejado de funcionar
            raise ValueError("cambios de Alemania: respuesta vacia")
        if expected and len(rows) < MIN_COMPLETE * expected:
            raise ValueError(f"cambios de Alemania incompletos: {len(rows)} de {expected} puntos")
        print(f"[de_mobidata] cambios desde {since:%Y-%m-%d %H:%M} UTC: {len(rows)} puntos ({time.monotonic() - start:.0f} s)", flush=True)
        return rows, lat, nbytes

    def _delta(self, now, prev, sync, deadline_at) -> Fetched:
        rows, lat, nbytes = self._changes(datetime.fromisoformat(sync["since"]) - OVERLAP, deadline_at)
        winner = self._get_json(DUPS_KEY) or {}
        out = dict(prev)
        for uid, e in rows.items():
            eid = e.get("evse_id") or uid
            if eid and winner.get(eid, uid) == uid:  # punto publicado por varias fuentes: solo cuenta el registro que uso el barrido completo
                out[eid] = (self.normalize_status(e.get("status")), e.get("status"))
        state = {SYNC_KEY: _dump({"since": now.isoformat(), "full": sync["full"]})}
        return Fetched(out, 200, lat, nbytes, {"delta": True}, state)

    def _get_json(self, key):
        raw = self.storage.get(key) if self.storage is not None else None
        return json.loads(raw) if raw else None

    def _previous(self, now) -> dict:
        if self.storage is None:
            return {}
        return cdc.load_state(self.storage, cdc.part_prefix(self.name, self.country, now)) or \
            cdc.load_state(self.storage, cdc.part_prefix(self.name, self.country, now - timedelta(days=1)))

    def fetch_dynamic(self, now: datetime | None = None) -> Fetched:
        now, start = now or datetime.now(timezone.utc), time.monotonic()
        sync = self._get_json(SYNC_KEY)
        prev = self._previous(now) if sync else {}
        last_full = datetime.fromisoformat(sync["full"]) if sync else None
        if not prev or cdc.forced() or now - last_full >= MAX_FULL_AGE:
            return self._full(now, LIVE_DEADLINE_S)
        warning = None
        if now.hour in FULL_HOURS and last_full.date() < now.date():
            try:
                return self._full(now, FULL_DEADLINE_S)
            except (TimeoutError, httpx.HTTPError) as e:
                warning = f"barrido completo fallido ({type(e).__name__}); se guardan solo los cambios"
                print(f"[de_mobidata] {warning}: {e}", flush=True)
        f = self._delta(now, prev, sync, start + LIVE_DEADLINE_S)
        if warning:
            f.notes["warning"] = warning
        return f


def _dump(obj) -> bytes:
    return json.dumps(obj, separators=(",", ":")).encode()
