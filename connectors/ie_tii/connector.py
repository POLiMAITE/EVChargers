"""Irlanda: TII / ZEVI DXP, OCPI 2.2.1 abierto (CC BY 4.0 segun documentacion). Pide uso razonable: sondear >= cada 15 min."""
from pathlib import Path

from connectors.ocpi_common import OcpiConnector
from core import http

BASE = "https://dxp.tii.ie/ocpi/"


class IeTii(OcpiConnector):
    name = "ie_tii"
    country = "IE"
    layers = ("dynamic", "static", "tariffs")
    mapping_file = Path(__file__).parent.parent / "nl_ndw" / "mapping.yaml"  # mismo vocabulario OCPI

    def _load(self, kind):
        r = http.get(BASE + kind, timeout=180)
        import json
        return json.loads(r.content), r

    def _locations(self, doc):
        return [loc for cpo in doc.get("cpo", []) for loc in cpo.get("locations", [])]

    def _tariffs(self, doc):
        return [t for cpo in doc.get("cpo", []) for t in cpo.get("tariffs", [])]
