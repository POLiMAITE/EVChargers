"""Alemania: MobiData BW (NVBW) OCPDB, OCPI 2.2 abierto, agregador de feeds con estado en tiempo real.

La API tiene limite de uso estricto (429 con limit>=500, ~4 s por peticion) y 112k ubicaciones, la mayoria del registro
de la Bundesnetzagentur SIN estado en vivo. Por eso solo se piden las fuentes con tiempo real (LIVE_SOURCES), con
paginacion limit=400 y pausas, y se ejecuta cada 3 horas (workflow propio; ~125 peticiones y ~40 min por captura). Se excluye opendata_swiss (duplica CH).
Licencias de las fuentes: CC0 / CC BY 4.0 (algunas sin licencia declarada): atribuir a MobiData BW y a cada operador.
"""
import json
import time

import httpx
from pathlib import Path

from connectors.ocpi_common import OcpiConnector
from core import http

BASE = "https://api.mobidata-bw.de/ocpdb/api/public/ocpi/2.2/locations"
LIVE_SOURCES = ("datex2_chargecloud", "datex2_e_clearing_net", "datex2_ecomovement", "datex2_enbw", "datex2_eulektro",
                "datex2_ewe", "datex2_inergia", "datex2_midorion", "datex2_smatrics", "datex2_taubert",
                "datex2_tesla", "datex2_wirelane", "eaaze_pbw", "ochp_albwerk")
PAGE = 400
PAUSE_S = 8.0  # medido: con pausas cortas la API devuelve 429 (ventana de uso muy estricta, respuestas de 3-11 s)
RETRY_429 = 8   # reintentos por pagina ante 429, con espera creciente (30 s, 60 s...)
RETRY_TRANSIENT = 3  # reintentos por pagina ante 5xx o errores de red/timeout
MAX_PAGES_PER_SOURCE = 200  # tope de seguridad (80k ubicaciones por fuente)
DEADLINE_S = 100 * 60  # plazo total por barrido: GitHub mata el job a los 120 min SIN registrar nada (2026-12-22); fallar antes deja ok=False en ingestion_runs


class DeMobidata(OcpiConnector):
    def _page(self, uid, offset):
        """Un solo nivel de reintento (este bucle; http.get con retries=1). 429: espera larga y respeta Retry-After.
        5xx y errores de red/timeout: hasta RETRY_TRANSIENT reintentos con espera corta (antes los hacia tenacity)."""
        n429 = nerr = 0
        while True:
            try:
                return http.get(BASE, params={"source_uid": uid, "limit": PAGE, "offset": offset},
                                headers={"Accept-Encoding": "gzip"}, timeout=120, retries=1)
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


    name = "de_mobidata"
    country = "DE"
    layers = ("dynamic", "static")
    confirm_missing = True
    slow = True  # cadencia propia (3 h dinamico, semanal estatico): fuera de los ciclos por defecto
    mapping_file = Path(__file__).parent.parent / "nl_ndw" / "mapping.yaml"  # vocabulario OCPI

    def _load(self, kind):
        items, total_bytes, lat, last = [], 0, 0, None
        start = time.monotonic()
        for uid in LIVE_SOURCES:
            before = len(items)
            offset = 0
            for _ in range(MAX_PAGES_PER_SOURCE):
                if time.monotonic() - start > DEADLINE_S:
                    raise TimeoutError(f"barrido de Alemania por encima de {DEADLINE_S // 60} min (fuente {uid}, {len(items)} ubicaciones): se aborta sin escribir datos parciales")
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
