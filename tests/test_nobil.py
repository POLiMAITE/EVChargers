"""Pruebas unitarias de NOBIL (Noruega y Suecia): sin red, con JSON fiel al esquema real de datadump.php."""
import json
from datetime import datetime, timezone

import pytest

from connectors.nobil import connector as N
from core import schemas as S
from core.clean import clean_static, coord_ok
from core.http import HttpResult
from core.redact import sanitize_text
from core.storage import LocalStorage
from jobs import build_site


def _conn(connector="Type 2", cap="22 kW - 400V 3-phase max 32A", mode="Mode 3", carrier="Electricity", uid=None, volt=None, amp=None):
    c = {
        "4": {"trans": connector},
        "5": {"trans": cap},
        "20": {"trans": mode},
        "26": {"trans": carrier},
    }
    if uid is not None:
        c["27"] = {"attrval": uid}
    if volt is not None:
        c["12"] = {"attrval": str(volt)}
    if amp is not None:
        c["31"] = {"attrval": str(amp)}
    return c


def _station(intl_id, pos, conns, *, op="Eviny", owned="Owner", open24="Yes", land="NOR"):
    return {
        "csmd": {
            "id": 1,
            "name": "Estacion",
            "Street": "Gate",
            "House_number": "10",
            "Zipcode": "0150",
            "City": "OSLO",
            "Municipality": "OSLO",
            "County": "Oslo",
            "Owned_by": owned,
            "Operator": op,
            "Position": pos,
            "Land_code": land,
            "International_id": intl_id,
        },
        "attr": {
            "st": {"24": {"trans": open24, "attrvalid": "1" if open24 == "Yes" else "2"}},
            "conn": conns,
        },
    }


def test_nobil_sin_clave_falla_sin_llamar_a_http(monkeypatch):
    llamadas = []
    monkeypatch.setattr(N.http, "get", lambda *a, **k: llamadas.append(1))
    with pytest.raises(RuntimeError, match="NOBIL_API_KEY"):
        N.NoNobil().fetch_static()
    assert llamadas == []


def test_nobil_agrupa_conectores_por_evse_uid_y_descarta_biogas_e_hidrogeno(monkeypatch):
    monkeypatch.setenv("NOBIL_API_KEY", "clave_ficticia_nobil_123")
    doc = {
        "chargerstations": [
            _station(
                "NOR_00010",
                "(59.9139,10.7522)",
                {
                    # Dos conectores compartiendo el mismo EVSE UID -> se funden en un EVSE DC de 150 kW
                    "1": _conn("CCS/Combo", "150 kW DC", "Mode 4", uid="u-fast-1"),
                    "2": _conn("CHAdeMO", "62,5 kW DC", "Mode 4", uid="u-fast-1"),
                    # Punto sin EVSE UID -> id basado en indice de conector (#c3)
                    "3": _conn("Type 2", "7,4 kW - 230V 1-phase max 32A", "Mode 3"),
                    # Surtidor de biogas -> debe descartarse
                    "4": _conn("Biogas", "CBG", "", carrier="Biogas"),
                },
            ),
            _station(
                "NOR_00011",
                "(60.3913,5.3221)",
                {
                    # Fallback a voltaje * amperaje cuando no hay "kW" en el texto
                    "1": _conn("Type 2", "400V 3-phase", "Mode 3", volt=230, amp=16),
                },
                op="",
                owned="Propietario Local",
                open24="No",
            ),
        ]
    }
    calls = []

    def fake_get(url, **kw):
        calls.append((url, kw.get("params")))
        return HttpResult(json.dumps(doc).encode(), 200, 12, {})

    monkeypatch.setattr(N.http, "get", fake_get)
    res = N.NoNobil().fetch_static()
    assert calls[0][1]["countrycode"] == "NOR"
    by_id = {r["evse_id"]: r for r in res.data}
    assert set(by_id) == {"NOR_00010#u-fast-1", "NOR_00010#c3", "NOR_00011#c1"}

    fast = by_id["NOR_00010#u-fast-1"]
    assert fast["country"] == "NO" and fast["source"] == "no_nobil"
    assert fast["max_power_kw"] == 150.0 and fast["current_type"] == "DC"
    assert fast["connector_types"] == "CCS/Combo;CHAdeMO" and fast["access_24h"] is True
    assert fast["address"] == "Gate 10" and fast["operator"] == "Eviny"

    ac = by_id["NOR_00010#c3"]
    assert abs(ac["max_power_kw"] - 7.4) < 1e-6 and ac["current_type"] == "AC"

    fb = by_id["NOR_00011#c1"]
    assert abs(fb["max_power_kw"] - 11.04) < 1e-6 and fb["operator"] == "Propietario Local" and fb["access_24h"] is False


def test_nobil_suecia_descarta_hidrogeno_y_bbox_filtra_coordenadas_erroneas(monkeypatch):
    monkeypatch.setenv("NOBIL_API_KEY", "clave_ficticia_nobil_456")
    doc = {
        "chargerstations": [
            _station("SWE_00001", "(59.3293,18.0686)", {
                "1": _conn("CCS/Combo", "400 KW DC", "Mode 4", uid="se-1"),
                "2": _conn("Hydrogen", "700 bar", "", carrier="Hydrogen"),
            }, land="SWE"),
            _station("SWE_00002", "(76.9006,-30.890)", {
                "1": _conn("Type 2", "11 kW - 400V 3-phase max 16A", "Mode 3"),
            }, land="SWE"),
        ]
    }
    monkeypatch.setattr(N.http, "get", lambda *a, **k: HttpResult(json.dumps(doc).encode(), 200, 15, {}))
    rows = N.SeNobil().fetch_static().data
    assert len(rows) == 2
    cleaned, dups, bad = clean_static(rows)
    assert dups == 0 and bad == 1
    assert cleaned[0]["lat"] == 59.3293 and cleaned[0]["max_power_kw"] == 400.0
    assert cleaned[1]["lat"] is None and cleaned[1]["lon"] is None
    assert coord_ok("NO", 59.91, 10.75) and not coord_ok("NO", 40.0, -3.0)
    assert coord_ok("SE", 59.33, 18.07) and not coord_ok("SE", 76.9, -30.8)


def test_nobil_registrado_oculto_si_vacio_y_visible_con_catalogo(tmp_path, monkeypatch):
    from jobs.run import REGISTRY
    assert "no_nobil" in REGISTRY and "se_nobil" in REGISTRY
    assert REGISTRY["no_nobil"].layers == ("static",) and REGISTRY["se_nobil"].layers == ("static",)
    assert not REGISTRY["no_nobil"].slow and not REGISTRY["se_nobil"].slow

    # Saneamiento de clave NOBIL_API_KEY
    monkeypatch.setenv("NOBIL_API_KEY", "SecNobilKey998877")
    assert "SecNobilKey998877" not in sanitize_text("error en datadump.php?apikey=SecNobilKey998877")

    st = LocalStorage(str(tmp_path / "data"))
    now = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
    s0 = build_site.build(st, tmp_path / "out0", now=now)
    ids0 = {e["id"] for e in s0["sources"]}
    assert "no_nobil" not in ids0 and "se_nobil" not in ids0

    # Una vez guardado un catalogo estatico, aparece en la web aunque no haya runs recientes
    row = dict(source="no_nobil", country="NO", station_id="NOR_1", evse_id="NOR_1#1",
               lat=59.91, lon=10.75, operator="Eviny", address="A", postcode="0150",
               municipality="OSLO", region="Oslo", max_power_kw=50.0, current_type="DC",
               connector_types="CCS/Combo", access_24h=True, tariff_ids=None, capture_date=now.date())
    st.put("static/source=no_nobil/capture_date=2026-12-01/static.parquet", S.to_parquet_bytes([row, {**row, "evse_id": "NOR_1#2", "lat": 59.92}], S.STATIC))
    s1 = build_site.build(st, tmp_path / "out1", now=now)
    no_entry = next(e for e in s1["sources"] if e["id"] == "no_nobil")
    assert no_entry["evse_total"] == 2 and no_entry["live"] is False
