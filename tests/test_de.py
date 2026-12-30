"""Alemania (`de_mobidata`): barrido completo de madrugada y solo cambios el resto del dia (docs/AUDIT_2026-12-29.md, M2)."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import yaml

from connectors.de_mobidata import connector as D
from core import cdc, http
from core.storage import LocalStorage
from jobs import run as R

NOCHE = datetime(2026, 12, 29, 1, 30, tzinfo=timezone.utc)
DIA = datetime(2026, 12, 29, 13, 20, tzinfo=timezone.utc)


def _res(doc):
    return http.HttpResult(json.dumps(doc).encode(), 200, 5)


class Api:
    """API simulada: `evses` = {uid: (evse_id, estado, fuente)}; `mod` = uids que devuelve modified_since."""
    def __init__(self, evses):
        self.evses, self.mod, self.calls = dict(evses), [], []
        self.falla_completo = None

    def _item(self, uid):
        eid, status, _ = self.evses[uid]
        return {"uid": uid, "evse_id": eid, "status": status}

    def __call__(self, conn, path, params):
        self.calls.append((path, dict(params)))
        off = params["offset"]
        if path == "locations":
            if self.falla_completo:
                raise self.falla_completo
            uids = [u for u, v in self.evses.items() if v[2] == params["source_uid"]]
            return _res({"items": [{"id": u, "evses": [self._item(u)]} for u in uids], "total_count": len(uids)})
        pag = self.mod[off:off + params["limit"]]
        doc = {"items": [self._item(u) for u in pag], "total_count": len(self.mod)}
        if off + params["limit"] < len(self.mod):
            doc["next_offset"] = off + params["limit"]
        return _res(doc)

    def rutas(self):
        return {p for p, _ in self.calls}


@pytest.fixture
def de(tmp_path, monkeypatch):
    monkeypatch.delenv("FORCE_KEYFRAME", raising=False)
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    monkeypatch.setattr(D, "LIVE_SOURCES", ("a", "b"))
    api = Api({"1": ("E1", "AVAILABLE", "a"), "2": ("E2", "AVAILABLE", "a"), "3": ("E3", "CHARGING", "b"), "4": ("E4", "AVAILABLE", "b")})
    monkeypatch.setattr(D.DeMobidata, "_request", lambda self, path, params: api(self, path, params))
    st = LocalStorage(str(tmp_path))
    reloj = {"now": NOCHE}

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return reloj["now"]
    monkeypatch.setattr(D, "datetime", Reloj)
    monkeypatch.setattr(R, "datetime", Reloj)

    def captura(t):
        reloj["now"] = t
        api.calls.clear()
        return R.run_layer(st, D.DeMobidata(), "dynamic")

    def estado(t):
        return cdc.load_state(st, cdc.part_prefix("de_mobidata", "DE", t))

    def runs():
        filas = []
        for k in st.list("meta/ingestion_runs/"):
            filas += R.S.read_parquet_bytes(st.get(k))
        return sorted(filas, key=lambda r: r["ts_utc"])
    return type("Env", (), dict(api=api, st=st, captura=staticmethod(captura), estado=staticmethod(estado), runs=staticmethod(runs)))


def test_primera_captura_completa_y_despues_solo_cambios(de):
    assert de.captura(DIA) and de.api.rutas() == {"locations"}  # sin estado previo: completo aunque sea de dia
    de.api.evses["1"], de.api.mod = ("E1", "CHARGING", "a"), ["1"]
    t = DIA + timedelta(hours=3)
    assert de.captura(t) and de.api.rutas() == {"evses"}
    p = de.api.calls[0][1]
    assert p["modified_since"] == "2026-12-29T13:10:00Z" and p["source_uids"] == "a,b" and p["limit"] == 1000  # inicio del barrido anterior - 10 min
    assert {k: v[1] for k, v in de.estado(t).items()} == {"E1": "CHARGING", "E2": "AVAILABLE", "E3": "CHARGING", "E4": "AVAILABLE"}
    assert [r["records"] for r in de.runs()] == [4, 4] and de.runs()[1]["events_written"] == 1


def test_barrido_completo_una_vez_cada_madrugada(de):
    de.captura(NOCHE)
    de.api.mod = ["2"]
    de.captura(NOCHE + timedelta(hours=3))
    assert de.api.rutas() == {"evses"}  # 04:30: el completo de hoy ya esta hecho
    de.captura(DIA)
    assert de.api.rutas() == {"evses"}
    de.captura(NOCHE + timedelta(days=1))
    assert de.api.rutas() == {"locations"}


def test_sin_completo_reciente_no_se_aceptan_mas_cambios_sueltos(de):
    de.captura(DIA)
    de.api.mod = ["2"]
    de.captura(DIA + timedelta(hours=26))
    assert de.api.rutas() == {"evses"}
    de.captura(DIA + timedelta(hours=47))
    de.api.falla_completo = TimeoutError("lento")
    assert de.captura(DIA + timedelta(hours=49)) is False  # a las 48 h: completo o error; el estado heredado no vive indefinidamente


@pytest.mark.parametrize("fallo", [TimeoutError("lento"), httpx.ConnectError("corte")])
def test_si_falla_el_completo_de_madrugada_se_guardan_los_cambios_y_se_avisa(de, fallo):
    de.captura(NOCHE)
    de.api.falla_completo, de.api.mod = fallo, ["2"]
    de.api.evses["2"] = ("E2", "OUTOFORDER", "a")
    t = NOCHE + timedelta(days=1)
    assert de.captura(t) and de.api.rutas() == {"locations", "evses"}
    assert de.estado(t)["E2"][1] == "OUTOFORDER" and "barrido completo fallido" in de.runs()[-1]["error"]
    de.api.falla_completo = None
    de.captura(t + timedelta(hours=3))
    assert de.api.rutas() == {"locations"}  # se reintenta en la siguiente captura de la madrugada


def test_un_fallo_no_adelanta_el_cursor(de):
    de.captura(NOCHE)
    antes = de.st.get(D.SYNC_KEY)
    de.api.mod = []  # filtro roto: cero cambios en horas no es creible
    assert de.captura(DIA) is False and de.st.get(D.SYNC_KEY) == antes
    for i in range(5, 40):
        de.api.evses[str(i)] = (f"E{i}", "AVAILABLE", "a")
    de.captura(NOCHE + timedelta(days=1))
    antes = de.st.get(D.SYNC_KEY)
    de.api.evses = {"1": ("E1", "AVAILABLE", "a")}  # completo parcial (1 de 39): lo rechaza el CDC despues de la descarga
    assert de.captura(NOCHE + timedelta(days=2)) is False and de.st.get(D.SYNC_KEY) == antes


def test_cambios_paginados_e_incompletos(de, monkeypatch):
    for i in range(5, 3000):
        de.api.evses[str(i)] = (f"E{i}", "AVAILABLE", "a")
    de.captura(NOCHE)
    de.api.mod = [str(i) for i in range(1, 2501)]
    assert de.captura(DIA) and [p["offset"] for _, p in de.api.calls] == [0, 1000, 2000]
    real = Api.__call__

    def cortada(self, conn, path, params):
        doc = json.loads(real(self, conn, path, params).content)
        doc.pop("next_offset", None)
        return _res(doc)
    monkeypatch.setattr(Api, "__call__", cortada)
    assert de.captura(DIA + timedelta(hours=3)) is False and "1000 de 2500" in de.runs()[-1]["error"]


def test_punto_publicado_por_dos_fuentes_conserva_el_mismo_registro(de):
    de.api.evses["9"] = ("E1", "OUTOFORDER", "b")  # E1 lo publican `a` (uid 1) y `b` (uid 9): vale el ultimo del barrido completo
    de.captura(NOCHE)
    assert de.estado(NOCHE)["E1"][1] == "OUTOFORDER" and json.loads(de.st.get(D.DUPS_KEY)) == {"E1": "9"}
    de.api.evses["1"], de.api.mod = ("E1", "CHARGING", "a"), ["1"]
    de.captura(DIA)
    assert de.estado(DIA)["E1"][1] == "OUTOFORDER"  # el otro registro no hace saltar la serie
    de.api.evses["9"], de.api.mod = ("E1", "AVAILABLE", "b"), ["1", "9"]
    de.captura(DIA + timedelta(hours=3))
    assert de.estado(DIA)["E1"][1] == "AVAILABLE"


def test_punto_retirado_desaparece_con_el_completo_y_los_cambios_no_borran_su_confirmacion(de):
    de.captura(NOCHE)
    del de.api.evses["4"]
    de.st.put(D.SYNC_KEY, json.dumps({"since": NOCHE.isoformat(), "full": (NOCHE - timedelta(days=1)).isoformat()}).encode())
    de.captura(NOCHE + timedelta(hours=1))  # segundo completo del mismo dia: primera falta, pendiente de confirmar
    pendiente = de.st.get("state/missing_de_mobidata.json")
    assert json.loads(pendiente) == ["E4"]
    de.api.mod = ["2"]
    de.captura(DIA)
    assert de.st.get("state/missing_de_mobidata.json") == pendiente and "E4" in de.estado(DIA)
    t = NOCHE + timedelta(days=1)
    de.captura(t)
    assert "E4" not in de.estado(t)


def test_force_keyframe_obliga_a_un_barrido_completo(de, monkeypatch):
    de.captura(NOCHE)
    monkeypatch.setenv("FORCE_KEYFRAME", "1")
    de.captura(DIA)
    assert de.api.rutas() == {"locations"}


def test_el_plazo_del_conector_vence_antes_que_el_del_workflow():
    peor_pagina = sum(30 * (n + 1) for n in range(D.RETRY_429)) / 60  # el plazo se mira entre paginas: una puede agotar sus esperas despues
    for fichero, plazo in (("dynamic-slow", D.LIVE_DEADLINE_S), ("static-slow", D.DEADLINE_S)):
        job = yaml.safe_load(Path(f".github/workflows/{fichero}.yml").read_text(encoding="utf-8"))["jobs"]["capture"]
        assert plazo / 60 + peor_pagina < job["timeout-minutes"] < 180
    assert 90 * 60 <= D.FULL_DEADLINE_S <= D.LIVE_DEADLINE_S - 45 * 60  # 2026-12-30: un completo de 85 min; y tiempo para los cambios si no llega


def test_los_cambios_respetan_el_plazo_total(monkeypatch):
    monkeypatch.setattr(D.time, "monotonic", lambda: 100.0)
    with pytest.raises(TimeoutError, match="fuera de plazo"):
        D.DeMobidata()._changes(NOCHE, 99.0)
