"""Validez de las medidas publicadas (auditoria 2026-12-19): regimenes, antiguedad por cadencia, hora 00 y cobertura."""
from datetime import datetime, timedelta, timezone

from core import cdc, schemas as S
from core.runlog import log_run
from core.storage import LocalStorage
from jobs import build_site as B
from jobs import profiles as P

UTC = timezone.utc


def _prof(st, src, date, hour, n, charging=0, occupied=0, age=0):
    row = dict(source=src, date=date, hour=hour, n=n, charging=charging, available=n - charging - occupied, occupied=occupied,
               out_of_order=0, unknown=0, operational=0, age_min=age)
    st.put(f"meta/daily_profile/source={src}/date={date}/profile.parquet", S.to_parquet_bytes([row], P.PROFILE))


def test_perfil_semanal_ignora_suiza_anterior_al_cambio_de_semantica(tmp_path):
    st = LocalStorage(str(tmp_path))
    _prof(st, "ch_ichtanke", "2026-12-14", 10, 100, charging=0, occupied=30)   # feed OICP: charging=0 porque no se informaba
    _prof(st, "ch_ichtanke", "2026-12-21", 10, 100, charging=20)               # OCPI (lunes 21/12)
    w = B._weekly(st)["ch_ichtanke"]
    assert w["days"] == 1 and w["metric"] == "charging" and w["tz"] == "Europe/Zurich"
    assert w["grid"][0][11] == 20.0                                           # el lunes 14/12 (0 %) no se mezcla con el 21/12 (20 %)
    _prof(st, "nl_ndw", "2026-12-14", 10, 100, charging=10)                    # otras fuentes no se tocan
    assert B._weekly(st)["nl_ndw"]["grid"][0][11] == 10.0


def test_antiguedad_maxima_sigue_a_la_cadencia(tmp_path):
    st = LocalStorage(str(tmp_path))
    _prof(st, "de_mobidata", "2026-12-14", 9, 100, charging=10, age=200)       # captura cada 3 h: 200 min es normal (tope 270)
    _prof(st, "nl_ndw", "2026-12-14", 9, 100, charging=10, age=200)            # 15 min: 200 min > 120, se descarta
    w = B._weekly(st)
    assert w["de_mobidata"]["grid"][0][10] == 10.0 and "nl_ndw" not in w


def test_hora_00_hereda_el_estado_final_de_ayer(tmp_path):
    st = LocalStorage(str(tmp_path))
    d0, d1 = datetime(2026, 12, 4, tzinfo=UTC), datetime(2026, 12, 5, tzinfo=UTC)
    cdc.write_cycle(st, "nl_ndw", "NL", {"a": (5, "CHARGING"), "b": (1, "AVAILABLE")}, "k0", d0 + timedelta(minutes=5))
    cdc.write_cycle(st, "nl_ndw", "NL", {"a": (1, "AVAILABLE"), "b": (1, "AVAILABLE")}, "e0", d0 + timedelta(hours=23, minutes=50))
    cdc.write_cycle(st, "nl_ndw", "NL", {"a": (1, "AVAILABLE"), "b": (1, "AVAILABLE")}, "k1", d1 + timedelta(minutes=2))  # keyframe del 5/12 tras 00:00:00
    for ts in (d0 + timedelta(hours=23, minutes=50), d1 + timedelta(minutes=2)):
        log_run(st, dict(run_id=ts.strftime("%H%M"), ts_utc=ts, source="nl_ndw", layer="dynamic", ok=True))
    P.profile_day(st, "nl_ndw", d1)
    rows = {r["hour"]: r for r in S.read_parquet_bytes(st.get("meta/daily_profile/source=nl_ndw/date=2026-12-05/profile.parquet"))}
    assert 0 in rows and rows[0]["n"] == 2 and rows[0]["charging"] == 0 and rows[0]["age_min"] == 10   # estado de ayer a las 23:50


def test_cobertura_se_mide_contra_el_dia_completo(tmp_path):
    st = LocalStorage(str(tmp_path))
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    # fuente activa desde el 18/12; el 19/12 solo capturo de 18:00 a 18:45 (un corte de 18 h) y el 20/12 no hay nada
    for d, h, m in ((18, 6, 0), (18, 6, 15), (19, 18, 0), (19, 18, 15), (19, 18, 30), (19, 18, 45)):
        log_run(st, dict(run_id=f"{d}{h}{m}", ts_utc=datetime(2026, 12, d, h, m, tzinfo=UTC), source="nl_ndw", layer="dynamic", ok=True))
    q = {r["date"]: r for r in B._quality(st, now)["nl_ndw"]}
    assert q["2026-12-18"]["expected"] == 18 * 4 + 1                                   # primer dia: desde su primera ejecucion (06:00)
    assert q["2026-12-19"]["ok"] == 4 and q["2026-12-19"]["expected"] == 96            # dia completo, no "4 de 4"
    assert q["2026-12-20"]["ok"] == 0 and q["2026-12-20"]["total"] == 0 and q["2026-12-20"]["expected"] == 48  # sin ejecuciones: 0 de N, ya no se omite


def test_patron_semanal_en_hora_local_con_horario_de_verano_y_cambio_de_dia(tmp_path):
    st = LocalStorage(str(tmp_path))
    _prof(st, "nl_ndw", "2026-07-06", 22, 100, charging=40)      # lunes 22:00 UTC en verano (UTC+2) = martes 00:00 local
    _prof(st, "ie_tii", "2026-12-14", 9, 100, charging=10)       # Dublin en invierno = UTC
    _prof(st, "fi_digitraffic", "2026-12-14", 9, 100, charging=10)  # Helsinki en invierno = UTC+2
    w = B._weekly(st)
    assert w["nl_ndw"]["grid"][1][0] == 40.0 and w["nl_ndw"]["tz"] == "Europe/Amsterdam"
    assert w["ie_tii"]["grid"][0][9] == 10.0 and w["fi_digitraffic"]["grid"][0][11] == 10.0
