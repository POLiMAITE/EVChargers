"""Precio y clima (jobs.context): recuperacion de dias perdidos, fusion con lo guardado y tope de tiempo. Sin red."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from core import schemas as S
from core.http import HttpResult
from core.storage import LocalStorage
from jobs import context as C

UTC = timezone.utc
HOY = datetime(2026, 12, 29, 5, 30, tzinfo=UTC)


class Api:
    """Energy-Charts simulada: de medianoche LOCAL (23:00 UTC del dia anterior) del inicio hasta las 23:00 UTC del final."""
    def __init__(self, monkeypatch, step=60):
        self.calls, self.down, self.step, self.now = [], False, step, HOY
        monkeypatch.setattr(C.http, "get", self.get)
        monkeypatch.setattr(C.time, "sleep", lambda s: None)
        monkeypatch.setattr(C, "ZONES", {"FR": "FR"})
        monkeypatch.setattr(C, "CITIES", {"FR-Paris": ("FR", 48.86, 2.35)})

    def get(self, url, params=None, **kw):
        self.calls.append((url, params, kw))
        if self.down:
            raise httpx.ConnectTimeout("sin respuesta")
        if "open-meteo" in url:
            d0 = datetime(self.now.year, self.now.month, self.now.day) - timedelta(days=params["past_days"])
            t = [(d0 + timedelta(hours=h)).isoformat(timespec="minutes") for h in range(24 * (params["past_days"] + 1))]
            body = {"hourly": {"time": t, "temperature_2m": [1.0] * len(t), "precipitation": [0.0] * len(t), "wind_speed_10m": [5.0] * len(t)}}
        else:
            a = datetime.strptime(params["start"], "%Y-%m-%d").replace(tzinfo=UTC) - timedelta(hours=1)
            b = datetime.strptime(params["end"], "%Y-%m-%d").replace(tzinfo=UTC) + timedelta(hours=23)
            ts = list(range(int(a.timestamp()), int(b.timestamp()), self.step * 60))
            body = {"unix_seconds": ts, "price": [50.0] * len(ts)}
        return HttpResult(json.dumps(body).encode(), 200, 5, {})


def _filas(st, base="context/price/zone=FR"):
    return {k.split("date=")[1][:10]: len(S.read_parquet_bytes(st.get(k))) for k in st.list(base + "/")}


@pytest.mark.parametrize("step,n", [(60, 24), (15, 96)])
def test_los_dias_ya_guardados_no_se_recortan(tmp_path, monkeypatch, step, n):
    """Antes cada captura reescribia el dia mas antiguo de su ventana con lo poco que traia de el (1 hora)."""
    st = LocalStorage(str(tmp_path))
    Api(monkeypatch, step)
    for i in range(5):
        assert C.prices(st, HOY + timedelta(days=i - 5))
    f = _filas(st)
    assert min(f) == "2026-12-22" and all(f[f"2026-12-{d}"] == n for d in range(22, 29)), f


def test_una_caida_de_varios_dias_se_recupera_sola(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path))
    api = Api(monkeypatch)
    api.now = HOY - timedelta(days=9)
    assert C.prices(st, api.now) and C.weather(st, api.now)
    api.down = True
    assert not C.prices(st, HOY - timedelta(days=3))
    api.down, api.now = False, HOY
    assert C.prices(st, HOY) and C.weather(st, HOY)
    f, w = _filas(st), _filas(st, "context/weather/location=FR-Paris")
    dias = [(HOY - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(1, 12)]
    assert all(f[d] == 24 and w[d] == 24 for d in dias)
    assert "2026-12-29" not in w                                      # hoy es prevision: no se guarda
    api.calls.clear()
    C.prices(st, HOY)
    assert api.calls[0][1]["start"] == "2026-12-27"                   # sin huecos, vuelve a la ventana corta


def test_no_se_multiplican_los_reintentos_y_hay_tope_de_tiempo(tmp_path, monkeypatch):
    st = LocalStorage(str(tmp_path))
    api = Api(monkeypatch)
    api.down = True
    reloj = [0.0]
    monkeypatch.setattr(C.time, "monotonic", lambda: reloj[0])
    real = api.get

    def lento(*a, **k):
        reloj[0] += 2 * C.TIMEOUT_S  # peor caso: agota conexion y lectura
        return real(*a, **k)
    monkeypatch.setattr(C.http, "get", lento)
    monkeypatch.setattr(C, "ZONES", {z: z for z in ("NL", "FI", "LT", "FR", "DE", "CH")})
    assert not C.prices(st, HOY)
    assert all(kw["retries"] == 1 for _, _, kw in api.calls)
    assert reloj[0] <= C.BUDGET_S + 2 * C.TIMEOUT_S                   # el tope se respeta aunque no responda nadie
    runs = [S.read_parquet_bytes(st.get(k))[0] for k in st.list("meta/ingestion_runs/")]
    assert len(runs) == 6 and not any(r["ok"] for r in runs) and any("agotado el tiempo" in r["error"] for r in runs)  # todas quedan registradas


def test_el_clima_se_confirma_aunque_fallen_los_precios(tmp_path, monkeypatch):
    orden = []

    class St(LocalStorage):
        def flush(self):
            orden.append("flush")
    st = St(str(tmp_path))
    monkeypatch.setattr(C, "load_dotenv", lambda: None)
    monkeypatch.setattr(C, "get_storage", lambda: st)
    monkeypatch.setattr(C, "weather", lambda s, n: orden.append("clima") or True)
    monkeypatch.setattr(C, "prices", lambda s, n: orden.append("precios") or False)
    assert C.main() == 1 and orden == ["clima", "flush", "precios", "flush"]
