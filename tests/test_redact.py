"""Pruebas de saneacion de secretos en core/http.py, core/redact.py, jobs/run.py, build_site.py y alerts.py."""
import json
import traceback
from urllib.parse import quote

import httpx
import pytest

from connectors.base import Connector
from connectors.de_mobidata import connector as de_mod
from connectors.kr_ev import connector as kr_mod
from connectors.uk_ocpi import connector as uk_mod
from core import http
from core.redact import sanitize_markdown_cell, sanitize_text
from core.storage import LocalStorage
from jobs import alerts, build_site, run as run_mod


def test_http_429_sanea_query_url_encoded_conserva_status_y_corta_cadena(monkeypatch, tmp_path, capsys):
    clave = "AbCd+1234/5678=="
    clave_enc = quote(clave, safe="")
    monkeypatch.setenv("KR_API_KEY", clave)

    class FakeClient:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get(self, url, headers=None, params=None):
            req = httpx.Request("GET", url, params=params)
            return httpx.Response(429, request=req, headers={"retry-after": "12"})

    monkeypatch.setattr(http.httpx, "Client", FakeClient)

    with pytest.raises(httpx.HTTPStatusError) as exc:
        http.get("https://apis.data.go.kr/B552584/EvCharger/getChargerInfo", params={"serviceKey": clave, "pageNo": 1}, retries=1)
    e = exc.value
    assert e.response.status_code == 429
    assert e.response.headers.get("retry-after") == "12"
    assert e.__cause__ is None and e.__context__ is None  # `from None` corta la cadena original
    tb = "".join(traceback.format_exception(type(e), e, e.__traceback__))
    for texto in (str(e), str(e.request.url), str(e.response.request.url)):
        assert clave not in texto and clave_enc not in texto and "serviceKey" not in texto
    assert clave not in tb and clave_enc not in tb

    # Integracion completa: run_layer dispara set_cooldown y no filtra la clave ni en stderr ni en summary.json ni en issues
    class FakeKr(Connector):
        name = "kr_ev"
        country = "KR"
        layers = ("dynamic",)
        cooldown_on_429 = True

        def fetch_dynamic(self):
            http.get("https://apis.data.go.kr/B552584/EvCharger/getChargerInfo", params={"serviceKey": clave}, retries=1)

    st = LocalStorage(str(tmp_path))
    assert run_mod.run_layer(st, FakeKr(), "dynamic") is False
    captured = capsys.readouterr()
    assert clave not in captured.out and clave_enc not in captured.out
    assert clave not in captured.err and clave_enc not in captured.err
    assert st.get("state/cooldown_kr_ev.json") is not None  # set_cooldown sigue disparandose tras 429 saneado

    # build_site + alerts nunca exponen la clave ni aunque un run antiguo la tuviera en ingestion_runs
    raw_err = f"HTTPStatusError: 429 https://api.test/?serviceKey={clave_enc}&foo=1 @usuario `rm`"
    assert clave not in sanitize_text(raw_err) and clave_enc not in sanitize_text(raw_err)
    _, body = alerts.render([dict(id="kr_ev", name="Corea", minutes=300, error=raw_err, runs="0/5")], "2026-12-08T00:00:00Z")
    assert clave not in body and clave_enc not in body and "@usuario" not in body and "@\u200busuario" in body and "`rm`" not in body


def test_de_mobidata_respeta_retry_after_con_excepcion_saneada(monkeypatch):
    clave = "Secret+Mob/99=="
    monkeypatch.setenv("KR_API_KEY", clave)
    llamadas = []

    class FakeClient:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get(self, url, headers=None, params=None):
            llamadas.append(1)
            req = httpx.Request("GET", url, params=params)
            if len(llamadas) == 1:
                return httpx.Response(429, request=req, headers={"retry-after": "9"})
            return httpx.Response(200, request=req, content=b'{"data": []}')

    esperas = []
    monkeypatch.setattr(http.httpx, "Client", FakeClient)
    monkeypatch.setattr(de_mod.time, "sleep", lambda s: esperas.append(s))
    res = de_mod.DeMobidata()._page("uid1", 0)
    assert res.status == 200 and esperas == [9]


def test_kr_ev_y_uk_ocpi_llaman_http_get_con_retries_1(monkeypatch):
    vistos = []

    def fake_get(*a, **kw):
        vistos.append(kw.get("retries"))
        raise http.HttpStatusError(429, "https://example.test/api?serviceKey=secreto123")

    monkeypatch.setenv("KR_API_KEY", "mi_clave_kr_12345")
    monkeypatch.setattr(kr_mod.http, "get", fake_get)
    with pytest.raises(http.HttpStatusError) as e_kr:
        kr_mod.KrEv()._sweep()
    assert "secreto123" not in str(e_kr.value)

    monkeypatch.setattr(uk_mod.http, "get", fake_get)
    with pytest.raises(uk_mod.RateLimited):
        uk_mod.UkOcpi()._fetch_feed({"id": "chargy", "url": "https://example.test/loc", "auth": "none"})

    assert vistos == [1, 1]


def test_build_site_sanea_last_error_en_summary_json(tmp_path, monkeypatch):
    clave = "hf_SuperSecretToken1234567890"
    monkeypatch.setenv("HF_TOKEN", clave)
    from datetime import datetime, timezone
    from core import schemas as S
    st = LocalStorage(str(tmp_path / "data"))
    now = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
    st.put(
        "meta/ingestion_runs/date=2026-12-08/run_1.parquet",
        S.to_parquet_bytes(
            [dict(run_id="r1", ts_utc=now, source="nl_ndw", layer="dynamic", ok=False,
                  error=f"fallo con {clave} y ?api_key=abc123456")],
            S.RUNS,
        ),
    )
    out = tmp_path / "site"
    build_site.build(st, out, now=now)
    txt = (out / "data" / "summary.json").read_text(encoding="utf-8")
    summary = json.loads(txt)
    nl = next(s for s in summary["sources"] if s["id"] == "nl_ndw")
    assert clave not in txt and "abc123456" not in txt and nl["last_error"] is not None


def test_sanitize_markdown_cell_neutraliza_menciones_pipes_y_backticks():
    out = sanitize_markdown_cell("Error | @POLiMAITE `cmd`\nlinea2")
    assert "|" not in out and "`" not in out and "\n" not in out and "@\u200bPOLiMAITE" in out
