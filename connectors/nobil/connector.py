"""NOBIL API v3 (Noruega y Suecia, CC BY 4.0 — Enova / Norsk elbilforening / Energimyndigheten).

Capa estatica (catalogo): https://nobil.no/api/server/datadump.php (cache de 1 h en servidor; descarga diaria).
Solo conectores electricos (Energy carrier == Electricity; descarta Biogas e Hidrogeno).
Los conectores con el mismo EVSE UID dentro de una estacion se agrupan en un unico EVSE (`<International_id>#<evseUId>`),
preparado para enlazar con el stream en tiempo real de Enova (`nobilId` + `evseUId`) cuando se suscriba.
"""
import json
import os
import re

from connectors.base import Connector, Fetched
from core import http
from core.util import utc_today

URL = "https://nobil.no/api/server/datadump.php"
_POS_RE = re.compile(r"\(\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\)")
_KW_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*kW\b", re.IGNORECASE)
_DC_CONNS = frozenset({"CCS/Combo", "CHAdeMO", "MCS"})
_AC_CONNS = frozenset({"Type 2", "Type 1", "Schuko CEE 7/4"})


def _f(x):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _parse_pos(pos):
    if not pos:
        return None, None
    m = _POS_RE.search(str(pos))
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def _parse_current(cap_trans: str, mode_trans: str, conn_trans: str):
    cu = cap_trans.upper()
    if "DC" in cu or mode_trans == "Mode 4" or conn_trans in _DC_CONNS:
        return "DC"
    if "PHASE" in cu or "AC" in cu or mode_trans in ("Mode 1", "Mode 2", "Mode 3") or conn_trans in _AC_CONNS:
        return "AC"
    return None


def _parse_kw(cap_trans: str, volt, amp):
    m = _KW_RE.search(cap_trans)
    if m:
        return _f(m.group(1))
    v, a = _f(volt), _f(amp)
    if v and a:
        mult = 3 if "3-phase" in cap_trans.lower() else 1
        return v * a * mult / 1000.0
    return None


def _parse_access_24h(st_attr: dict):
    a24 = st_attr.get("24") if isinstance(st_attr, dict) else None
    if not isinstance(a24, dict):
        return None
    tr = str(a24.get("trans") or "").strip().lower()
    if tr == "yes" or str(a24.get("attrvalid") or "") == "1":
        return True
    if tr == "no" or str(a24.get("attrvalid") or "") == "2":
        return False
    return None


def _clean_str(val):
    if val is None:
        return None
    s = str(val).strip()
    return s or None


class _NobilBase(Connector):
    layers = ("static",)
    nobil_cc = ""  # "NOR" o "SWE"

    def fetch_static(self) -> Fetched:
        key = os.getenv("NOBIL_API_KEY", "").strip()
        if not key:
            raise RuntimeError(f"{self.name}: falta la variable NOBIL_API_KEY")
        r = http.get(
            URL,
            params={"apikey": key, "countrycode": self.nobil_cc, "format": "json", "file": "false"},
            headers={"Accept": "application/json"},
            timeout=180,
        )
        doc = json.loads(r.content)
        stations = doc.get("chargerstations") or []
        rows, today = [], utc_today()

        for st in stations:
            csmd = st.get("csmd") or {}
            intl_id = _clean_str(csmd.get("International_id")) or f"{self.nobil_cc}_{csmd.get('id')}"
            lat, lon = _parse_pos(csmd.get("Position"))
            op = _clean_str(csmd.get("Operator")) or _clean_str(csmd.get("Owned_by"))
            street = _clean_str(csmd.get("Street"))
            num = _clean_str(csmd.get("House_number"))
            addr = " ".join(p for p in (street, num) if p) or None
            postcode = _clean_str(csmd.get("Zipcode"))
            muni = _clean_str(csmd.get("Municipality")) or _clean_str(csmd.get("City"))
            region = _clean_str(csmd.get("County"))

            attr = st.get("attr") or {}
            access_24h = _parse_access_24h(attr.get("st") or {})
            conns = attr.get("conn") or {}
            if not isinstance(conns, dict):
                continue

            # Agrupar conectores que comparten EVSE UID dentro de la estacion
            evses: dict[str, dict] = {}
            for cid, c in conns.items():
                if not isinstance(c, dict):
                    continue
                ec = _clean_str((c.get("26") or {}).get("trans"))
                if ec and ec.lower() != "electricity":
                    continue  # descarta Biogas, Hydrogen, etc.
                cap_trans = _clean_str((c.get("5") or {}).get("trans")) or ""
                mode_trans = _clean_str((c.get("20") or {}).get("trans")) or ""
                conn_trans = _clean_str((c.get("4") or {}).get("trans")) or ""
                kw = _parse_kw(cap_trans, (c.get("12") or {}).get("attrval"), (c.get("31") or {}).get("attrval"))
                ctype = _parse_current(cap_trans, mode_trans, conn_trans)

                uid = _clean_str((c.get("27") or {}).get("attrval"))
                eid = f"{intl_id}#{uid}" if uid else f"{intl_id}#c{cid}"
                g = evses.get(eid)
                if g is None:
                    g = {"kws": [], "types": set(), "has_dc": False, "has_ac": False}
                    evses[eid] = g
                if kw is not None:
                    g["kws"].append(kw)
                if conn_trans:
                    g["types"].add(conn_trans)
                if ctype == "DC":
                    g["has_dc"] = True
                elif ctype == "AC":
                    g["has_ac"] = True

            for eid, g in evses.items():
                rows.append(dict(
                    source=self.name,
                    country=self.country,
                    station_id=intl_id,
                    evse_id=eid,
                    lat=lat,
                    lon=lon,
                    operator=op,
                    address=addr,
                    postcode=postcode,
                    municipality=muni,
                    region=region,
                    max_power_kw=max(g["kws"]) if g["kws"] else None,
                    current_type="DC" if g["has_dc"] else ("AC" if g["has_ac"] else None),
                    connector_types=";".join(sorted(g["types"])) or None,
                    access_24h=access_24h,
                    tariff_ids=None,
                    capture_date=today,
                ))

        return Fetched(rows, r.status, r.latency_ms, len(r.content))


class NoNobil(_NobilBase):
    name = "no_nobil"
    country = "NO"
    nobil_cc = "NOR"


class SeNobil(_NobilBase):
    name = "se_nobil"
    country = "SE"
    nobil_cc = "SWE"
