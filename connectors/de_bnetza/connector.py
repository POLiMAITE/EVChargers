"""Alemania: Ladesaeulenregister de la Bundesnetzagentur (BNetzA). SOLO CATALOGO (sin estado en vivo): complementa a `de_mobidata` (subconjunto con tiempo real).

Fuente: CSV publico (~60 MB, UTF-8 con BOM, `;`, decimales con coma) enlazado desde https://www.bundesnetzagentur.de/ladeinfrastruktur con nombre
`Ladesaeulenregister_BNetzA_AAAA-MM-DD.csv`, publicado cada pocas semanas. Licencia: CC BY 4.0 segun la BNetzA (confirmar la mencion exacta en su pagina; atribuir
«Bundesnetzagentur, Ladesaeulenregister»). Solo incluye las instalaciones de operadores que han completado el procedimiento de notificacion: el total real en
Alemania es MAYOR que el del registro (lo dice la propia fuente).
Unidad: una fila por PUNTO DE CARGA (EVSE). Cada fila del CSV es una Ladeeinrichtung (instalacion) con hasta 6 puntos; `evse_id` = la EVSE-ID de ese punto si el
registro la informa (~37 % de los puntos), si no `DE-BNA-<Ladeeinrichtungs-ID>-<n>` (estable mientras el registro no renumere). `station_id` = la Ladeeinrichtungs-ID.
Hay ~120 IDs de instalacion repetidos con filas identicas: `clean_static` las cuenta como duplicados. Se descarga en streaming (>20 MB).
"""
import csv
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from urllib.parse import urljoin

import httpx

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

PAGE = "https://www.bundesnetzagentur.de/ladeinfrastruktur"
DATA_BASE = "https://data.bundesnetzagentur.de/Bundesnetzagentur/DE/Fachthemen/ElektrizitaetundGas/E-Mobilitaet/"
FILE_RE = re.compile(r"""(?:href=["'])?([^"'\s<>]*Ladesaeulenregister_BNetzA_(\d{4}-\d{2}-\d{2})\.csv)""")
MAX_BYTES = 200_000_000
FALLBACK_DAYS = 40  # si la pagina no se puede leer: se prueba (HEAD) cada fecha hacia atras, con pausa


def _num(x):
    try:
        return float(str(x).strip().replace(",", "."))
    except ValueError:
        return None


def _kw(x):
    """'22', '22,5' o '22; 22' (varios conectores en el punto) -> el maximo en kW; None si no hay dato."""
    vals = [v for v in (_num(p) for p in str(x or "").split(";")) if v]
    return max(vals) if vals else None


def _current(types: str):
    t = types.upper()
    return "DC" if "DC" in t else ("AC" if "AC" in t else None)


def latest_url() -> tuple[str, str]:
    """(url, fecha) del CSV mas reciente: primero leyendo la pagina de la BNetzA; si no, probando fechas hacia atras (HEAD, pausa de 1 s)."""
    try:
        found = {d: urljoin(PAGE, u) for u, d in FILE_RE.findall(http.get(PAGE, timeout=60).content.decode("utf-8", "replace"))}
        if found:
            d = max(found)
            return found[d], d
    except Exception as e:
        print(f"[de_bnetza] no se pudo leer la pagina ({type(e).__name__}); se prueban fechas")
    import time
    day = utc_today()
    for _ in range(FALLBACK_DAYS):
        url = f"{DATA_BASE}Ladesaeulenregister_BNetzA_{day:%Y-%m-%d}.csv"
        try:
            if httpx.head(url, headers={"User-Agent": http.UA}, follow_redirects=True, timeout=30).status_code == 200:
                return url, f"{day:%Y-%m-%d}"
        except httpx.HTTPError:
            pass
        day -= timedelta(days=1)
        time.sleep(1)
    raise RuntimeError("no se encontro el CSV del registro de la BNetzA")


def parse(path, today):
    """Filas estaticas (una por punto de carga) del CSV. La cabecera se localiza por su primera columna (el fichero lleva un bloque de metadatos antes)."""
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        hdr = None
        for r in csv.reader(f, delimiter=";"):
            if hdr is None:
                if r and r[0].strip() == "Ladeeinrichtungs-ID":
                    hdr = r
                continue
            if not r or not r[0].strip():
                continue
            d = dict(zip(hdr, r))
            sid = d["Ladeeinrichtungs-ID"].strip()
            try:
                n = max(1, min(int(d.get("Anzahl Ladepunkte") or 1), 6))
            except ValueError:
                n = 1
            street = " ".join(p for p in (d.get("Straße", "").strip(), d.get("Hausnummer", "").strip()) if p)
            hours = d.get("Öffnungszeiten", "").strip()
            lat, lon = _num(d.get("Breitengrad")), _num(d.get("Längengrad"))
            for i in range(1, n + 1):
                types = d.get(f"Steckertypen{i}", "").strip()
                rows.append(dict(
                    source="de_bnetza", country="DE", station_id=sid,
                    evse_id=d.get(f"EVSE-ID{i}", "").strip() or f"DE-BNA-{sid}-{i}",
                    lat=lat, lon=lon, operator=d.get("Betreiber", "").strip() or None, address=street or None,
                    postcode=d.get("Postleitzahl", "").strip() or None, municipality=d.get("Ort", "").strip() or None,
                    region=d.get("Bundesland", "").strip() or None,
                    max_power_kw=_kw(d.get(f"Nennleistung Stecker{i}")) or _kw(d.get("Nennleistung Ladeeinrichtung [kW]")),
                    current_type=_current(types), connector_types=";".join(p.strip() for p in types.split(";") if p.strip()) or None,
                    access_24h=True if hours == "247" else (False if hours == "Eingeschränkt" else None),
                    tariff_ids=None, capture_date=today))
    if hdr is None:
        raise ValueError("cabecera 'Ladeeinrichtungs-ID' no encontrada: el formato del CSV ha cambiado")
    return rows


class DeBnetza(Connector):
    name = "de_bnetza"
    country = "DE"
    layers = ("static",)
    slow = True  # fichero grande y que cambia cada pocas semanas: lo ejecuta static-slow.yml (semanal), no el ciclo diario

    def fetch_static(self) -> Fetched:
        url, stamp = latest_url()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "register.csv"
            r = http.stream_to_file(url, dest, max_bytes=MAX_BYTES)
            rows = parse(dest, utc_today())
        return Fetched(rows, r.status, r.latency_ms, r.nbytes, {"edicion": stamp, "url": url})
