"""Genera los datos de la web (site_out/data/*.json) a partir del almacen y copia site/index.html.

python -m jobs.build_site [--out site_out]

Produce:
  summary.json  KPIs y salud por fuente + hora de generacion
  series.json   evolucion ultimas 24 h (% por estado) por fuente
  points.json   estaciones agrupadas para el mapa (arrays compactos)
"""
import argparse
import hashlib
import io
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from dotenv import load_dotenv

from connectors.uk_ocpi.connector import FEEDS_KEY, MAX_INHERIT
from core import schemas as S
from core.clean import coord_ok, isolated_mask
from core.redact import sanitize_text
from core.storage import get_storage

MAX_AGE_MIN = 120  # un valor horario del patron semanal solo cuenta si la ultima captura es de hace <= 120 min
NON_OPERATIONAL_RAW = {"REMOVED", "PLANNED", "EvseNotFound", "__MISSING__"}  # no cuentan como cargador operativo
SOURCES = {  # nombre mostrado, pais, tiene_estado_en_vivo, distingue_CHARGING
    "nl_ndw": ("Países Bajos", "NL", True, True),
    "ie_tii": ("Irlanda", "IE", True, True),
    "fi_digitraffic": ("Finlandia", "FI", True, True),
    "lt_vialietuva": ("Lituania", "LT", True, True),
    "de_mobidata": ("Alemania (parcial)", "DE", True, True),
    "ch_ichtanke": ("Suiza", "CH", True, True),  # OCPI desde 2026-12-19 (antes OICP: solo Occupied)
    "lu_chargy": ("Luxemburgo (Chargy)", "LU", True, True),
    "at_econtrol": ("Austria", "AT", True, True),
    "uk_ubitricity": ("Reino Unido (Ubitricity)", "GB", True, True),
    "es_reve": ("España (REVE)", "ES", True, False),
    "es_nap": ("España (catálogo DGT)", "ES", False, False),
    "fr_irve": ("Francia", "FR", True, False),  # estado en vivo solo en parte del catalogo (PARTIAL_LIVE)
    "no_nobil": ("Noruega", "NO", False, False),
    "se_nobil": ("Suecia", "SE", False, False),
    "uk_ocpi": ("Reino Unido (parcial)", "GB", True, True),  # agregador propio de feeds OCPI de operadores; oculto mientras no tenga datos
    "kr_ev": ("Corea del Sur", "KR", True, True),  # preparada, sin activar: se oculta mientras no tenga datos (HIDE_IF_EMPTY)
}
# Fuentes SIN captura programada (o solo catalogo): no aparecen mientras no tengan datos. Una fuente en vivo con cron NO puede estar aqui: al caer
# mas de un dia desapareceria de la web y su alerta se cerraria como «recuperada» (lo comprueba tests/test_workflows.py).
HIDE_IF_EMPTY = {"uk_ubitricity", "kr_ev", "no_nobil", "se_nobil"}
# Se capturan pero no se publican (licencia sin confirmar): solo se vigila su salud (summary.watched) y se calcula su perfil horario.
WATCH_ONLY = {"pl_eipa": "Polonia (no publicada)", "pt_mobie": "Portugal (no publicada)", "dk_spirii": "Dinamarca, Spirii (no publicada)"}
FEED_STATE = {"uk_ocpi": FEEDS_KEY}  # fuentes formadas por varios operadores: hora del ultimo barrido correcto de cada uno
ST = S.STATUS
PARTIAL_LIVE = {"fr_irve"}  # el catalogo es mas amplio que el estado en vivo: el resto de puntos sigue en el mapa como "sin datos en vivo"
OPERATIONAL_ONLY = {"es_reve"}  # solo informan operativo / fuera de servicio (sin libre/ocupado/cargando)
# Fuentes que empezaron a distinguir CHARGING en una fecha: antes de ella `charging`=0 solo porque la fuente no lo informaba (no es 0 % real).
# El patron semanal de `charging` las ignora anteriores a esa fecha; no se mezclan regimenes distintos en la misma celda.
CHARGING_SINCE = {"ch_ichtanke": "2026-12-19"}
# Huso horario de cada fuente: el patron semanal se agrupa por dia de la semana y hora LOCAL (con horario de verano), no UTC
SOURCE_TZ = {"nl_ndw": "Europe/Amsterdam", "ie_tii": "Europe/Dublin", "fi_digitraffic": "Europe/Helsinki", "lt_vialietuva": "Europe/Vilnius",
             "de_mobidata": "Europe/Berlin", "ch_ichtanke": "Europe/Zurich", "es_reve": "Europe/Madrid", "at_econtrol": "Europe/Vienna", "lu_chargy": "Europe/Luxembourg", "fr_irve": "Europe/Paris", "uk_ocpi": "Europe/London", "uk_ubitricity": "Europe/London", "kr_ev": "Asia/Seoul"}
CADENCE_MIN = {"uk_ubitricity": 30, "at_econtrol": 30, "de_mobidata": 180, "es_reve": 30, "kr_ev": 120, "uk_ocpi": 30, "pl_eipa": 30, "pt_mobie": 30, "dk_spirii": 30}  # cadencia nominal en minutos (por defecto 15)


def _read(storage, key):
    b = storage.get(key)
    return pq.read_table(io.BytesIO(b)) if b else None


def _read_many(storage, keys):
    """Descarga en paralelo (HF: una peticion por fichero)."""
    with ThreadPoolExecutor(max_workers=8) as ex:
        return [t for t in ex.map(lambda k: _read(storage, k), keys) if t is not None]


def _day_tables(storage, source, day):
    tag = f"year={day:%Y}/month={day:%m}/day={day:%d}/"
    keys = [k for k in storage.list(f"dynamic/source={source}/")
            if tag in k and (k.rsplit("/", 1)[-1] == "keyframe.parquet" or k.rsplit("/", 1)[-1].startswith("events"))]
    return [t.select(["evse_id", "ts_utc", "status", "status_raw"]) for t in _read_many(storage, keys)]


def _load_runs(storage, days):
    """Todas las ejecuciones de los dias indicados, leidas UNA vez (antes se releian por cada fuente)."""
    keys = [k for d in days for k in storage.list(f"meta/ingestion_runs/date={d:%Y-%m-%d}/")]
    rows = []
    for t in _read_many(storage, keys):
        rows += t.to_pylist()
    return sorted(rows, key=lambda r: r["ts_utc"])


def replay(tables, sample_ts):
    """Reproduce eventos en orden temporal. Devuelve (estado_final, [(ts, {status:count})] en sample_ts)."""
    if not tables:
        return {}, []
    t = pa.concat_tables(tables, promote_options="permissive").sort_by("ts_utc")
    ids, ts, stat, raw = (t.column(c).to_pylist() for c in ("evse_id", "ts_utc", "status", "status_raw"))
    state, counts, series, i, n = {}, defaultdict(int), [], 0, len(ids)
    for s in sorted(sample_ts):
        while i < n and ts[i] <= s:
            old = state.get(ids[i])
            if old is not None:
                counts[old[0]] -= 1
            new = (None, None) if raw[i] in NON_OPERATIONAL_RAW else (stat[i], raw[i])
            if new[0] is None:
                state.pop(ids[i], None)
            else:
                state[ids[i]] = new
                counts[new[0]] += 1
            i += 1
        series.append((s, dict(counts)))
    while i < n:  # resto de eventos tras la ultima muestra
        old = state.get(ids[i])
        if old is not None:
            counts[old[0]] -= 1
        if raw[i] in NON_OPERATIONAL_RAW:
            state.pop(ids[i], None)
        else:
            state[ids[i]] = (stat[i], raw[i])
            counts[stat[i]] += 1
        i += 1
    return state, series


def _pct(counts, key):
    tot = sum(counts.values()) or 1
    return round(100 * counts.get(key, 0) / tot, 2)


def latest_static(storage, source):
    keys = [k for k in storage.list(f"static/source={source}/") if k.endswith("static.parquet")]
    if not keys:
        return None, None
    k = max(keys)
    t = _read(storage, k)
    date = k.split("capture_date=")[1].split("/")[0]
    return t.select(["evse_id", "lat", "lon", "max_power_kw"]).to_pylist(), date


def _weekly(storage):
    """Patron semanal por fuente: media de % (cargando; ocupado si la fuente no distingue; fuera de servicio si solo informa operativo) por dia de la semana y hora LOCAL del pais (SOURCE_TZ)."""
    keys = [k for k in storage.list("meta/daily_profile/") if k.endswith("profile.parquet")]
    acc = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))  # src -> (wd,h) -> [suma %, n]
    days = defaultdict(set)
    seen = set()  # un dia puede estar en el fichero mensual y reescrito como fichero diario: se cuenta una vez
    for t in _read_many(storage, keys):
        for r in t.to_pylist():
            src = r["source"]
            if src not in SOURCES or not r["n"]:
                continue
            if (src, r["date"], r["hour"]) in seen:
                continue
            seen.add((src, r["date"], r["hour"]))
            if (r.get("age_min") or 0) > max(MAX_AGE_MIN, 1.5 * CADENCE_MIN.get(src, 15)):
                continue  # la hora hereda un estado de una captura demasiado antigua (p. ej. una fuente que fallo varias horas): no se promedia. El tope sigue a la cadencia (Alemania, 3 h, usa 270 min: igual que la ventana de profiles.py)
            if SOURCES[src][3] and src not in OPERATIONAL_ONLY and r["date"] < CHARGING_SINCE.get(src, "0000-00-00"):
                continue  # antes de CHARGING_SINCE la fuente no informaba "cargando"
            if src in OPERATIONAL_ONLY:  # solo informa operativo/averiado: el patron util es el % fuera de servicio
                num = r["out_of_order"]
            else:
                num = r["charging"] if SOURCES[src][3] else r["occupied"] + r["charging"]
            loc = datetime.strptime(r["date"], "%Y-%m-%d").replace(hour=r["hour"], tzinfo=timezone.utc).astimezone(ZoneInfo(SOURCE_TZ.get(src, "UTC")))
            wd, hh = loc.weekday(), loc.hour
            a = acc[src][(wd, hh)]
            a[0] += 100 * num / r["n"]
            a[1] += 1
            days[src].add(r["date"])
    out = {}
    for src, cells in acc.items():
        grid = [[None] * 24 for _ in range(7)]
        for (wd, h), (sm, n) in cells.items():
            grid[wd][h] = round(sm / n, 2)
        out[src] = dict(grid=grid, days=len(days[src]), tz=SOURCE_TZ.get(src, "UTC"),
                        metric="out_of_order" if src in OPERATIONAL_ONLY else ("charging" if SOURCES[src][3] else "occupied"))
    return out


def _quality(storage, now, ndays=7):
    """Capturas correctas / esperadas por dia y fuente (ultimos ndays), a partir de ingestion_runs."""
    ds = [datetime(d.year, d.month, d.day, tzinfo=timezone.utc) for d in ((now - timedelta(days=i)).date() for i in range(ndays))]
    runs = _load_runs(storage, ds)
    out = {}
    for src, (_, _, live, _) in SOURCES.items():
        if not live:
            continue
        cad = CADENCE_MIN.get(src, 15)
        rows = []
        src_runs = [r for r in runs if r["source"] == src and r["layer"] == "dynamic"]
        if not src_runs:
            out[src] = rows
            continue
        first = src_runs[0]["ts_utc"]  # runs viene ordenado; antes de la primera ejecucion de la fuente no hay base de comparacion
        for d in reversed(ds):
            tag = f"{d:%Y-%m-%d}"
            if d + timedelta(days=1) <= first:
                continue
            rs = [r for r in src_runs if r["ts_utc"].strftime("%Y-%m-%d") == tag]
            # la cuenta esperada es la del dia completo (un corte de 00:00 a 18:00 ya no da "100 %"); solo el primer dia de la fuente empieza en su primera ejecucion.
            # Un dia sin ninguna ejecucion cuenta como 0 de N esperadas (antes se omitia y ocultaba la caida).
            start = max(d, first)
            end = min(now, d + timedelta(days=1))
            exp = max(1, int((end - start).total_seconds() // 60 // cad) + (0 if start == d else 1))  # desde 00:00 del dia: N = 1440/cad; desde una primera ejecucion: se cuenta tambien esa
            rows.append(dict(date=tag, ok=sum(1 for r in rs if r["ok"]), total=len(rs), expected=exp))
        out[src] = rows
    return out


def _health(runs, now, since) -> dict:
    """Salud de la capa dinamica a partir de sus ejecuciones (ordenadas en el tiempo)."""
    ok = [r for r in runs if r["ok"]]
    last, last24 = (ok[-1] if ok else None), [r for r in runs if r["ts_utc"] >= since]
    return dict(last_capture_utc=last["ts_utc"].isoformat() if last else None,
                last_latency_ms=last["latency_ms"] if last else None,
                runs_24h=len(last24), runs_ok_24h=sum(1 for r in last24 if r["ok"]),
                last_error=(sanitize_text(next((r["error"] for r in reversed(runs) if not r["ok"]), None)) or None
                            if not last or runs[-1]["ts_utc"] > last["ts_utc"] else None),  # solo si sigue sin recuperarse
                stale_minutes=round((now - last["ts_utc"]).total_seconds() / 60) if last else None)


def _feeds_down(storage, src, now) -> list[dict]:
    """Operadores de una fuente agregada que llevan mas de MAX_INHERIT sin responder: sus puntos figuran como desconocidos."""
    raw = storage.get(FEED_STATE[src]) if src in FEED_STATE else None
    out = []
    for fid, f in (json.loads(raw) if raw else {}).items():
        age = now - datetime.fromisoformat(f["ok"]) if f.get("ok") else None
        if age is None or age > MAX_INHERIT:
            out.append(dict(id=fid, name=f.get("name") or fid, minutes=round(age.total_seconds() / 60) if age is not None else None))
    return out


def build(storage, out: Path, now: datetime | None = None):
    now = now or datetime.now(timezone.utc)
    days = [(now - timedelta(days=1)).date(), now.date()]
    days = [datetime(d.year, d.month, d.day, tzinfo=timezone.utc) for d in days]
    since = now - timedelta(hours=24)
    summary, series, points = {"sources": []}, {}, []
    errors = {}
    all_runs = _load_runs(storage, days)

    reve_static = False  # hay catalogo de REVE utilizable (es_reve va antes que es_nap en SOURCES)
    for src, (label, cc, live, has_charging) in SOURCES.items():
        n_sources, n_points = len(summary["sources"]), len(points)
        try:  # una fuente con datos corruptos no debe congelar la web de todos los paises
            if src == "es_nap" and reve_static:
                continue  # el catalogo de REVE (mismo pais) lo sustituye: evita puntos duplicados en el mapa
            if src in HIDE_IF_EMPTY and not any(r["source"] == src and r["ok"] for r in all_runs) and (live or latest_static(storage, src)[0] is None):
                continue  # fuente preparada pero aun sin ninguna captura correcta: no aparece en la web
            idx = len(summary["sources"])  # indice de la fuente en summary.sources (lo usa points.json)
            entry = dict(id=src, name=label, country=cc, live=live, has_charging=has_charging, cadence_min=CADENCE_MIN.get(src, 15),
                         operational_only=src in OPERATIONAL_ONLY)
            state = {}
            if live:
                runs = [r for r in all_runs if r["source"] == src and r["layer"] == "dynamic"]
                ok_runs = [r for r in runs if r["ok"]]
                state, ser = {}, []
                for d in days:  # cada dia parte de su keyframe: el estado se reinicia (los EVSE ausentes no sobreviven)
                    tabs = _day_tables(storage, src, d)
                    if not tabs:
                        continue
                    nxt = d + timedelta(days=1)
                    samples = [r["ts_utc"] for r in ok_runs if d <= r["ts_utc"] < nxt and r["ts_utc"] >= since]
                    st_d, ser_d = replay(tabs, samples)
                    state, ser = st_d, ser + ser_d
                counts = defaultdict(int)
                for v in state.values():
                    counts[v[0]] += 1
                tot = sum(counts.values())
                entry.update(
                    evse_total=tot,
                    counts={S.STATUS_NAME[k].lower(): v for k, v in counts.items()},
                    pct_available=_pct(counts, ST["AVAILABLE"]), pct_charging=_pct(counts, ST["CHARGING"]),
                    pct_occupied=round(_pct(counts, ST["OCCUPIED"]) + _pct(counts, ST["RESERVED"]), 2),
                    pct_out_of_order=_pct(counts, ST["OUT_OF_ORDER"]), pct_unknown=_pct(counts, ST["UNKNOWN"]),
                    pct_operational=_pct(counts, ST["OPERATIONAL"]),
                    **_health(runs, now, since))
                if src in FEED_STATE:
                    entry["feeds_down"] = _feeds_down(storage, src, now)
                series[src] = [dict(t=s.isoformat(),
                                    available=_pct(c, ST["AVAILABLE"]), charging=_pct(c, ST["CHARGING"]),
                                    occupied=round(_pct(c, ST["OCCUPIED"]) + _pct(c, ST["RESERVED"]), 2),
                                    out_of_order=_pct(c, ST["OUT_OF_ORDER"])) for s, c in ser]
            rows, sdate = latest_static(storage, src)
            if src == "es_reve":
                reve_static = bool(rows)
            entry["static_date"] = sdate
            if rows is None and not live:
                entry["evse_total"] = 0
            # agrupar EVSE en estaciones por posicion (~10 m)
            grp = {}
            for r in rows or []:
                if not coord_ok(cc, r["lat"], r["lon"]):
                    continue  # coordenadas ausentes o fuera del pais (errores de la fuente; datos antiguos ya guardados)
                st = state.get(r["evse_id"])
                has_live = live and st is not None
                if live and st is None and not (src in PARTIAL_LIVE and state):
                    continue  # EVSE retirado/no operativo
                key = (round(r["lat"], 4), round(r["lon"], 4), has_live)
                g = grp.setdefault(key, [r["lat"], r["lon"], 0, 0, 0, 0, 0, 0, 0.0])  # tot,av,chg,occ,ooo,unk,kw
                g[2] += 1
                if st:
                    s = st[0]
                    if s == ST["AVAILABLE"]: g[3] += 1
                    elif s == ST["CHARGING"]: g[4] += 1
                    elif s in (ST["OCCUPIED"], ST["RESERVED"]): g[5] += 1
                    elif s == ST["OUT_OF_ORDER"]: g[6] += 1
                    else: g[7] += 1
                g[8] = max(g[8], r["max_power_kw"] or 0)
            for key, g in grp.items():
                if g[2]:
                    points.append([round(g[0], 5), round(g[1], 5), idx, g[2], g[3], g[4], g[5], g[6], g[7],
                                   round(g[8], 1), 1 if key[2] else 0])
            if not live:
                entry["evse_total"] = sum(g[2] for g in grp.values())
            entry["stations"] = len({k[:2] for k, g in grp.items() if g[2]})
            summary["sources"].append(entry)
        except Exception as e:
            del summary["sources"][n_sources:], points[n_points:]
            series.pop(src, None)
            errors[src] = sanitize_text(f"{type(e).__name__}: {e}")[:300]
            print(f"[build_site] fuente {src} omitida: {errors[src]}")

    # puntos aislados (>100 km de cualquier otro): errores de coordenadas en pleno mar que la caja del pais no atrapa
    lonely = isolated_mask([(p[0], p[1]) for p in points])
    for p, lone in zip(points, lonely):
        if lone and not summary["sources"][p[2]].get("live"):
            summary["sources"][p[2]]["evse_total"] -= p[3]
        if lone:
            summary["sources"][p[2]]["stations"] -= 1
    points = [p for p, lone in zip(points, lonely) if not lone]
    if errors:
        summary["build_errors"] = errors  # jobs.check_stale falla si hay alguno: la omision nunca es silenciosa
    summary["watched"] = [dict(id=src, name=name, live=True, cadence_min=CADENCE_MIN[src],
                               **_health([r for r in all_runs if r["source"] == src and r["layer"] == "dynamic"], now, since))
                          for src, name in WATCH_ONLY.items()]
    summary["weekly"] = _weekly(storage)
    summary["quality"] = _quality(storage, now)
    summary["generated_utc"] = now.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    data = out / "data"
    data.mkdir(exist_ok=True)
    # Cada publicacion nombra SUS ficheros con el hash del contenido y summary.json dice cuales son: la web nunca mezcla dos publicaciones
    # (los puntos guardan el indice de la fuente) y no vuelve a bajar los que no han cambiado. Se conservan los nombres fijos.
    summary["files"] = {}
    for name, txt in (("series", json.dumps(series)), ("points", json.dumps(points, separators=(",", ":")))):
        for old in data.glob(f"{name}.*.json"):
            old.unlink()
        raw = txt.encode("utf-8")
        fname = f"{name}.{hashlib.sha256(raw).hexdigest()[:10]}.json"
        for f in (f"{name}.json", fname):
            (data / f).write_bytes(raw)
        summary["files"][name] = fname
    (data / "summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    page = Path(__file__).resolve().parent.parent / "site" / "index.html"
    shutil.copy(page, out / "index.html")
    shutil.copy(page.with_name("metodologia.html"), out / "metodologia.html")
    shutil.copy(page.with_name("style.css"), out / "style.css")
    shutil.copy(page.with_name("app.js"), out / "app.js")
    shutil.copy(page.with_name("i18n.js"), out / "i18n.js")
    shutil.copytree(page.with_name("fonts"), out / "fonts", dirs_exist_ok=True)
    # Version por contenido en los recursos: GitHub Pages cachea ~10 min y un index.html antiguo con un app.js nuevo (o al reves) rompe la web
    ver = hashlib.sha256((out / "app.js").read_bytes() + (out / "style.css").read_bytes() + (out / "i18n.js").read_bytes()).hexdigest()[:10]
    # copias con el hash en el nombre: un index.html antiguo en cache sigue pidiendo SU app.<hash>.js (se conservan las sin hash)
    shutil.copy(out / "app.js", out / f"app.{ver}.js")
    shutil.copy(out / "style.css", out / f"style.{ver}.css")
    shutil.copy(out / "i18n.js", out / f"i18n.{ver}.js")
    for name in ("index.html", "metodologia.html"):
        f = out / name
        f.write_text(f.read_text(encoding="utf-8").replace('src="app.js"', f'src="app.{ver}.js"')
                     .replace('src="i18n.js"', f'src="i18n.{ver}.js"')
                     .replace('href="style.css"', f'href="style.{ver}.css"'), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    return summary


def main() -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site_out")
    a = ap.parse_args()
    s = build(get_storage(read_only=True), Path(a.out))
    for e in s["sources"]:
        print(f"[site] {e['id']}: evse={e.get('evse_total')} estaciones={e.get('stations')} "
              f"ultima={e.get('last_capture_utc')}")
    if not any(e.get("live") and e.get("evse_total") for e in s["sources"]):
        # almacen inaccesible o vacio: con codigo de error el workflow no sube nada, sigue publicada la web anterior y se abre la alerta
        print("[site] ERROR: ninguna fuente en vivo tiene datos; no se publica")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
