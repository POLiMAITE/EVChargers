"""Conector de Corea del Sur (K-eco / data.go.kr): sin red, con respuestas XML simuladas con los campos documentados."""
import pytest

from connectors.kr_ev import connector as K
from core.http import HttpResult


def item(stat_id, chger, stat="2", upd="20261206121020", lat="37.5", lng="127.0", power="급속", typ="04", nm="Operador X"):
    return (f"<item><statId>{stat_id}</statId><chgerId>{chger}</chgerId><stat>{stat}</stat><statUpdDt>{upd}</statUpdDt>"
            f"<lat>{lat}</lat><lng>{lng}</lng><powerType>{power}</powerType><chgerType>{typ}</chgerType><busiNm>{nm}</busiNm>"
            f"<addr>Seoul</addr><zcode>11</zcode></item>")


def page(items, total, code="00"):
    return (f"<response><header><resultCode>{code}</resultCode><resultMsg>OK</resultMsg></header><body><items>{''.join(items)}"
            f"</items><totalCount>{total}</totalCount></body></response>").encode()


def _patch(monkeypatch, pages):
    monkeypatch.setenv("KR_API_KEY", "abc%2Bdef")
    monkeypatch.setattr(K, "PAUSE_S", 0)
    calls = []

    def fake_get(url, **kw):
        calls.append(kw["params"])
        return HttpResult(pages[kw["params"]["pageNo"] - 1], 200, 5)
    monkeypatch.setattr(K.http, "get", fake_get)
    return calls


def test_dinamico_mapea_estados_marca_de_tiempo_utc_y_decodifica_la_clave(monkeypatch):
    calls = _patch(monkeypatch, [page([item("S1", "01", "2"), item("S1", "02", "3"), item("S2", "01", "4"), item("S3", "01", "99")], 4)])
    f = K.KrEv().fetch_dynamic()
    assert calls[0]["serviceKey"] == "abc+def" and calls[0]["numOfRows"] == 9999  # la clave codificada se decodifica una vez
    d = f.data
    assert d["S1-01"][:2] == (1, "2") and d["S1-02"][:2] == (5, "3") and d["S2-01"][:2] == (3, "4")  # libre, cargando, fuera de servicio
    assert d["S3-01"][:2] == (0, "99")  # codigo desconocido: UNKNOWN con el original guardado, nada inventado
    assert d["S1-01"][2].isoformat() == "2026-12-06T03:10:20+00:00"  # 12:10:20 KST = 03:10:20 UTC


def test_estatico_extrae_coordenadas_potencia_y_operador(monkeypatch):
    _patch(monkeypatch, [page([item("S1", "01", power="급속"), item("S1", "02", power="완속", lat="x")], 2)])
    rows = K.KrEv().fetch_static().data
    assert rows[0]["country"] == "KR" and rows[0]["current_type"] == "DC" and rows[0]["lat"] == 37.5 and rows[0]["operator"] == "Operador X"
    assert rows[1]["current_type"] == "AC" and rows[1]["lat"] is None


def test_paginacion_y_barrido_incompleto(monkeypatch):
    monkeypatch.setattr(K, "PAGE", 2)
    _patch(monkeypatch, [page([item("S1", "01"), item("S1", "02")], 4), page([item("S2", "01"), item("S2", "02")], 4)])
    assert len(K.KrEv().fetch_dynamic().data) == 4
    _patch(monkeypatch, [page([item("S1", "01")], 100), page([], 100)])
    with pytest.raises(ValueError, match="incompleto"):
        K.KrEv().fetch_dynamic()


def test_errores_de_la_pasarela_de_data_go_kr(monkeypatch):
    err = lambda code, msg: f"<OpenAPI_ServiceResponse><cmmMsgHeader><errMsg>SERVICE ERROR</errMsg><returnAuthMsg>{msg}</returnAuthMsg><returnReasonCode>{code}</returnReasonCode></cmmMsgHeader></OpenAPI_ServiceResponse>".encode()
    _patch(monkeypatch, [err("30", "SERVICE_KEY_IS_NOT_REGISTERED_ERROR")])
    with pytest.raises(ValueError, match="clave no registrada"):
        K.KrEv().fetch_dynamic()
    _patch(monkeypatch, [err("22", "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR")])
    with pytest.raises(K.RateLimited):
        K.KrEv().fetch_dynamic()


def test_sin_clave_no_hace_peticiones():
    with pytest.raises(RuntimeError, match="KR_API_KEY"):
        K.KrEv().fetch_dynamic()


def test_corea_esta_registrada_pero_no_entra_en_los_ciclos_por_defecto():
    from jobs.run import REGISTRY
    c = REGISTRY["kr_ev"]
    assert c.slow and c.confirm_missing and c.cooldown_on_429 and c.country == "KR"
