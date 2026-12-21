"""Registro de la Bundesnetzagentur (solo catalogo, CSV grande en streaming) y core.http.stream_to_file. Sin red."""
import httpx
import pytest

from connectors.de_bnetza import connector as B
from core import http
from datetime import date

HDR = ("Ladeeinrichtungs-ID;Betreiber;Anzeigename (Karte);Status;Art der Ladeeinrichtung;Anzahl Ladepunkte;Nennleistung Ladeeinrichtung [kW];"
       "Inbetriebnahmedatum;Straße;Hausnummer;Adresszusatz;Postleitzahl;Ort;Kreis/kreisfreie Stadt;Bundesland;Breitengrad;Längengrad;"
       "Standortbezeichnung;Informationen zum Parkraum;Bezahlsysteme;Öffnungszeiten;Öffnungszeiten: Wochentage;Öffnungszeiten: Tageszeiten;"
       "Steckertypen1;Nennleistung Stecker1;EVSE-ID1;Public Key1;Steckertypen2;Nennleistung Stecker2;EVSE-ID2;Public Key2;"
       "Steckertypen3;Nennleistung Stecker3;EVSE-ID3;Public Key3")
META = "Ladesäulenregister Bundesnetzagentur;;;\n;;;\nHinweis: ;;;\nLetzte Aktualisierung vom: 08.12.2026;;;\n;;;\nAllgemeine Informationen;;;;1. Ladepunkt;;;\n"


def _csv(tmp_path, rows):
    p = tmp_path / "r.csv"
    p.write_text(META + HDR + "\n" + "\n".join(rows) + "\n", encoding="utf-8-sig")
    return p


def test_parse_expande_un_punto_por_ladepunkt_y_convierte_formatos(tmp_path):
    p = _csv(tmp_path, [
        # instalacion 1: 2 puntos, 1.o con EVSE-ID y potencia 'a; b', 2.o sin EVSE-ID; 24/7; decimales con coma
        "100;Operador A;A;In Betrieb;Schnellladeeinrichtung;2;150;01.01.2024;Hauptstr.;5;;10115;Berlin;Berlin;Berlin;52,520008;13,404954;;;;247;;;"
        '"DC Fahrzeugkupplung Typ Combo 2 (CCS); DC CHAdeMO";"150; 50";DE*AAA*E1;;AC Typ 2 Steckdose;22;;;;;;',
        # instalacion 2: sin horario, sin potencia por punto (cae a la de la instalacion), con restriccion
        "101;Operador B;B;In Betrieb;Normalladeeinrichtung;1;11,5;01.01.2023;;;;80331;München;München;Bayern;48,1;11,5;;;;Eingeschränkt;;;AC Typ 2 Steckdose;;;;;;;;;;;;",
        "102;Operador C;C;In Betrieb;Normalladeeinrichtung;;22;;;;;;;;;48,2;11,6;;;;Keine Angabe;;;;;;;;;;;;;;;",   # sin n de puntos: 1
    ])
    rows = B.parse(p, date(2026, 12, 21))
    by = {r["evse_id"]: r for r in rows}
    assert set(by) == {"DE*AAA*E1", "DE-BNA-100-2", "DE-BNA-101-1", "DE-BNA-102-1"}
    a, a2, b, c = by["DE*AAA*E1"], by["DE-BNA-100-2"], by["DE-BNA-101-1"], by["DE-BNA-102-1"]
    assert a["max_power_kw"] == 150 and a["current_type"] == "DC" and a["connector_types"].startswith("DC Fahrzeugkupplung")
    assert a["lat"] == 52.520008 and a["lon"] == 13.404954 and a["address"] == "Hauptstr. 5" and a["access_24h"] is True
    assert a2["current_type"] == "AC" and a2["max_power_kw"] == 22 and a2["station_id"] == "100"
    assert b["max_power_kw"] == 11.5 and b["access_24h"] is False and b["address"] is None   # potencia de la instalacion como respaldo
    assert c["access_24h"] is None and c["current_type"] is None and c["connector_types"] is None   # sin dato: NULL, nada inventado
    assert all(r["source"] == "de_bnetza" and r["country"] == "DE" for r in rows)


def test_potencia_con_varios_conectores_toma_el_maximo():
    assert B._kw("22; 22") == 22 and B._kw("50; 150,5") == 150.5 and B._kw("") is None and B._kw("x") is None


def test_cambio_de_formato_falla_en_vez_de_devolver_basura(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("columna;otra\n1;2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="formato"):
        B.parse(p, date(2026, 12, 21))


def test_latest_url_toma_la_edicion_mas_reciente_de_la_pagina(monkeypatch):
    html = (b'<a href="https://data.bundesnetzagentur.de/x/Ladesaeulenregister_BNetzA_2026-11-20.csv">a</a>'
            b'<a href="/files/Ladesaeulenregister_BNetzA_2026-12-08.csv">b</a><a href="x/Ladesaeulenregister_BNetzA_2026-12-08.xlsx">c</a>')
    monkeypatch.setattr(B.http, "get", lambda url, **kw: http.HttpResult(html, 200, 1, {}))
    url, d = B.latest_url()
    assert d == "2026-12-08" and url == "https://www.bundesnetzagentur.de/files/Ladesaeulenregister_BNetzA_2026-12-08.csv"


def test_latest_url_sin_pagina_prueba_fechas_hacia_atras(monkeypatch):
    monkeypatch.setattr(B.http, "get", lambda url, **kw: (_ for _ in ()).throw(httpx.ConnectError("x")))
    monkeypatch.setattr(B, "utc_today", lambda: date(2026, 12, 10))
    import time
    monkeypatch.setattr(time, "sleep", lambda s: None)
    seen = []

    def head(url, **kw):
        seen.append(url[-14:-4])
        return httpx.Response(200 if "2026-12-08" in url else 404)
    monkeypatch.setattr(B.httpx, "head", head)
    url, d = B.latest_url()
    assert d == "2026-12-08" and seen == ["2026-12-10", "2026-12-09", "2026-12-08"]


# --- core.http.stream_to_file ---
REAL_CLIENT = httpx.Client


def _mock(monkeypatch, handler):
    real = REAL_CLIENT
    monkeypatch.setattr(http.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(http.time, "sleep", lambda s: None)


def test_stream_to_file_escribe_por_trozos_y_cuenta_bytes(monkeypatch, tmp_path):
    _mock(monkeypatch, lambda req: httpx.Response(200, content=b"x" * 3_000_000, headers={"x-a": "1"}))
    r = http.stream_to_file("https://h.test/f.csv?k=secreto", tmp_path / "f")
    assert r.nbytes == 3_000_000 and (tmp_path / "f").stat().st_size == 3_000_000 and r.status == 200 and r.content == b""


def test_stream_to_file_respeta_el_maximo(monkeypatch, tmp_path):
    _mock(monkeypatch, lambda req: httpx.Response(200, content=b"x" * 5000))
    with pytest.raises(ValueError, match="maximo"):
        http.stream_to_file("https://h.test/f", tmp_path / "f", max_bytes=1000)


def test_stream_to_file_reintenta_5xx_pero_no_4xx_y_no_filtra_la_query(monkeypatch, tmp_path):
    calls = []

    def h(req):
        calls.append(1)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, content=b"ok")
    _mock(monkeypatch, h)
    assert http.stream_to_file("https://h.test/f", tmp_path / "f").nbytes == 2 and len(calls) == 3
    calls.clear()
    _mock(monkeypatch, lambda req: (calls.append(1), httpx.Response(404))[1])
    with pytest.raises(http.HttpStatusError) as e:
        http.stream_to_file("https://h.test/f?apikey=SECRETO", tmp_path / "g")
    assert e.value.status == 404 and "SECRETO" not in str(e.value) and len(calls) == 1
    _mock(monkeypatch, lambda req: httpx.Response(500))
    with pytest.raises(http.HttpStatusError) as e2:
        http.stream_to_file("https://h.test/f?apikey=SECRETO", tmp_path / "h", attempts=2)
    assert e2.value.status == 500 and "SECRETO" not in str(e2.value)


def test_registro_alemania_solo_estatico_y_lento():
    from jobs.run import REGISTRY
    c = REGISTRY["de_bnetza"]
    assert c.layers == ("static",) and c.slow and c.country == "DE" and "de_bnetza" not in {n for n in REGISTRY if not REGISTRY[n].slow}
