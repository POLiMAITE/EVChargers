"""Paises Bajos: NDW / DOT-NL, ficheros OCPI abiertos (sin registro), regenerados cada pocos minutos."""
import gzip
import json
from pathlib import Path

from connectors.ocpi_common import OcpiConnector
from core import http

BASE = "https://opendata.ndw.nu/"
FILES = {"static": "charging_point_locations_ocpi.json.gz", "dynamic": "charging_point_locations_ocpi.json.gz",
         "tariffs": "charging_point_tariffs_ocpi.json.gz"}


class NlNdw(OcpiConnector):
    name = "nl_ndw"
    country = "NL"
    layers = ("dynamic", "static", "tariffs")
    mapping_file = Path(__file__).with_name("mapping.yaml")

    def _load(self, kind):
        r = http.get(BASE + FILES[kind], timeout=240)
        raw = r.content
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return json.loads(raw), r
