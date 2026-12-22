from datetime import datetime, timezone

from connectors.fr_irve import connector as fr
from core import http
from core.schemas import STATUS

DYN = """id_pdc_itinerance,etat_pdc,occupation_pdc,horodatage,etat_prise_type_2,etat_prise_type_combo_ccs,etat_prise_type_chademo,etat_prise_type_ef
FRA1,en_service,libre,2026-12-22T10:00:00+01:00,,,,
FRA1,en_service,occupe,2026-12-22 11:00:00+00:00,,,,
FRA2,hors_service,libre,2026-12-21 08:00:00,,,,
FRA3,en_service,libre,2018-10-01 17:18:13,,,,
FRA4,en_service,inconnu,2026-12-22T10:00:00Z,,,,
FRA5,raro,raro,2026-12-22T10:00:00Z,,,,
"""


def test_dinamico_toma_la_fila_mas_reciente_y_no_da_por_libre_un_dato_viejo(monkeypatch):
    monkeypatch.setattr(http, "get", lambda url, **k: http.HttpResult(DYN.encode(), 200, 1))
    f = fr.FrIrve().fetch_dynamic(now=datetime(2026, 12, 22, 12, tzinfo=timezone.utc))
    d = f.data
    assert d["FRA1"][:2] == (STATUS["OCCUPIED"], "en_service|occupe")
    assert d["FRA1"][2] == datetime(2026, 12, 22, 11, tzinfo=timezone.utc)
    assert d["FRA2"][0] == STATUS["OUT_OF_ORDER"] and d["FRA2"][2] is None  # sin huso: no se guarda como dato de la fuente
    assert d["FRA3"][:2] == (STATUS["UNKNOWN"], "en_service|libre")  # antiguo: UNKNOWN, codigo original intacto
    assert d["FRA4"][0] == STATUS["OPERATIONAL"]
    assert d["FRA5"][0] == STATUS["UNKNOWN"]
    assert f.notes["stale"] == 1


def test_estatico_usa_coordenadas_consolidadas(monkeypatch, tmp_path):
    csv_text = ("id_station_itinerance,id_pdc_itinerance,nom_operateur,adresse_station,code_insee_commune,coordonneesXY,puissance_nominale,"
                "prise_type_2,prise_type_combo_ccs,horaires,consolidated_longitude,consolidated_latitude\n"
                'FRS1,FRA1,Op,Rue 1,75056,"[48.8,2.3]",150,false,true,24/7,2.3,48.8\n')

    def fake(url, dest, **k):
        dest.write_text(csv_text, encoding="utf-8")
        r = http.HttpResult(b"", 200, 1)
        r.nbytes = len(csv_text)
        return r

    monkeypatch.setattr(http, "stream_to_file", fake)
    row = fr.FrIrve().fetch_static().data[0]
    assert (row["lat"], row["lon"]) == (48.8, 2.3)
    assert row["current_type"] == "DC" and row["access_24h"] and row["max_power_kw"] == 150


def test_web_mantiene_en_el_mapa_los_puntos_sin_estado_en_vivo(tmp_path):
    from core import cdc, schemas as S
    from core.storage import LocalStorage
    from jobs import build_site
    st = LocalStorage(str(tmp_path / "data"))
    now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    base = dict(source="fr_irve", country="FR", lat=48.8, lon=2.3, max_power_kw=22.0)
    rows = [dict(base, evse_id="FRA1", station_id="s"), dict(base, evse_id="FRA2", station_id="s")]
    st.put("static/source=fr_irve/capture_date=2026-12-22/static.parquet", S.to_parquet_bytes(rows, S.STATIC))
    ts = now.replace(hour=11)
    cdc.write_cycle(st, "fr_irve", "FR", {"FRA1": (STATUS["AVAILABLE"], "en_service|libre", None)}, "r1", ts)
    from core.runlog import log_run
    log_run(st, dict(run_id="r1", ts_utc=ts, source="fr_irve", layer="dynamic", ok=True))
    s = build_site.build(st, tmp_path / "out", now=now)
    e = next(x for x in s["sources"] if x["id"] == "fr_irve")
    assert e["live"] and e["evse_total"] == 1 and e["stations"] == 1
    import json
    pts = json.loads((tmp_path / "out" / "data" / "points.json").read_text())
    mine = [p for p in pts if s["sources"][p[2]]["id"] == "fr_irve"]
    assert sorted((p[3], p[4], p[10]) for p in mine) == [(1, 0, 0), (1, 1, 1)]
