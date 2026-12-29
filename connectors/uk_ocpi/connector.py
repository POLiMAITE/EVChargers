"""Reino Unido: agregador propio de feeds OCPI 2.2.1 de operadores (Public Charge Point Regulations 2023, datos abiertos bajo OGL).

No hay un registro nacional abierto, asi que cada operador es un feed (feeds.yaml). Un feed puede ser anonimo o requerir una clave que
el operador concede por solicitud (variable de entorno UK_<OPERADOR>_TOKEN). Solo se usan los feeds `enabled: true` con URL.
Los feeds se descargan en serie con pausa (un WAF de char.gy devolvio 403 a esta IP tras ~8 peticiones seguidas): un 403 o un 429 se
tratan como cuota agotada: ESE feed queda en enfriamiento hasta la hora siguiente (state/cooldown_uk_ocpi_<feed>.json), sin
afectar a los demas. Aislamiento por feed (2026-12-19): si un feed falla pero otro responde, en la capa dinamica los EVSE del feed caido
conservan su ultimo estado conocido (no se emiten tombstones falsos; necesita state/uk_owner.json, que escribe cada barrido completo) y la
ejecucion queda OK con un aviso en ingestion_runs.error. Ese estado heredado CADUCA (2026-12-29): pasadas MAX_INHERIT desde la ultima captura
correcta del operador (state/uk_feeds.json) sus EVSE pasan a UNKNOWN con status_raw `__STALE__`; antes se conservaban sin limite (Shell estuvo
congelado del 23 al 29-12-2026). En estatico y tarifas, las filas del operador caido se toman de la captura anterior y conservan su
`capture_date` original. Si fallan todos los feeds, falla la ejecucion.
"""
import base64
import json
import os
import time
from pathlib import Path

import httpx
import yaml

from datetime import datetime, timedelta, timezone

from connectors.base import Fetched
from connectors.ocpi_common import OcpiConnector
from core import cdc, http, schemas as S

PAUSE_S = float(os.getenv("UK_PAUSE_S", "2.0"))  # 1 peticion cada 2 s: el WAF de char.gy bloqueo a esta IP con ~8 seguidas sin pausa
MAX_PAGES = 500
MIN_COMPLETE = 0.995
HERE = Path(__file__).parent
OWNER_KEY = "state/uk_owner.json"  # evse_id -> feed que lo publica (para heredar estado si ese feed cae)
TARIFF_OWNER_KEY = "state/uk_tariffs_owner.json"  # "party_id|tariff_id" -> feed
FEEDS_KEY = "state/uk_feeds.json"  # feed -> {"name", "ok": hora del ultimo barrido dinamico correcto}; lo lee jobs.build_site para avisar
MAX_INHERIT = timedelta(hours=3)   # mismo umbral que jobs.check_stale: mas alla, un estado heredado seria inventar datos


class RateLimited(Exception):
    status = 429


class _Res:  # resultado agregado de un barrido: lo que espera OcpiConnector (status, latency_ms) y los bytes descargados
    def __init__(self, nbytes, ms):
        self.content, self.status, self.latency_ms, self.nbytes = b"", 200, ms, nbytes


def load_feeds(path=None):
    d = yaml.safe_load(Path(path or HERE / "feeds.yaml").read_text(encoding="utf-8"))
    return d["feeds"]


def _headers(feed):
    kind = feed.get("auth", "none")
    if kind == "none":
        return {}
    secret = os.getenv(feed.get("env", ""), "").strip()
    if not secret:
        raise RuntimeError(f"feed {feed['id']}: falta la variable {feed.get('env')} (ver docs/UK_OPERATORS.md)")
    if kind == "token":
        return {"Authorization": "Token " + base64.b64encode(secret.encode()).decode()}
    if kind == "token_raw":
        return {"Authorization": f"Token {secret}"}
    if kind == "bearer":
        return {"Authorization": f"Bearer {secret}"}
    if kind == "basic":
        return {"Authorization": "Basic " + base64.b64encode(secret.encode()).decode()}
    if kind == "header":  # cabecera personalizada (p. ej. GRIDSERVE: ec-subscription-key)
        name = feed.get("header")
        if not name:
            raise ValueError(f"feed {feed['id']}: auth header requiere la clave `header` (nombre de la cabecera)")
        return {name: secret}
    raise ValueError(f"feed {feed['id']}: auth desconocida {kind}")


class UkOcpi(OcpiConnector):
    name = "uk_ocpi"
    country = "GB"
    layers = ("dynamic", "static", "tariffs")
    slow = True               # no entra en los ciclos por defecto: workflow propio (uk.yml)
    confirm_missing = True    # feeds paginados sobre datos vivos
    cooldown_on_429 = False   # el enfriamiento es POR FEED (state/cooldown_uk_ocpi_<feed>.json), no de toda la fuente
    max_requests_per_hour = 4
    failed: dict = {}         # feed -> motivo, del ultimo _load (siempre se reasigna, nunca se muta)
    budget_per_layer = True   # 2026-12-19: static/tariffs diarios chocaban con los 2 barridos dinamicos (RateLimitExceeded 4/4) y se perdian las tarifas
    mapping_file = HERE / "mapping.yaml"

    def _get_page(self, feed, target, params):
        retry_429 = int(feed.get("retry_429", 0))
        hdrs = _headers(feed) | {"Accept": "application/json"}
        n429 = 0
        while True:
            try:
                return http.get(target, headers=hdrs, params=params, timeout=120, retries=1)
            except http.HttpStatusError as e:
                if e.status in (403, 429):
                    raise RateLimited(f"{feed['id']}: HTTP {e.status} (bloqueo o cuota); se espera a la hora siguiente") from e
                raise
            except httpx.HTTPStatusError as e:
                if e.response.status_code != 429:
                    raise
                if n429 >= retry_429:
                    raise RateLimited(f"{feed['id']}: HTTP 429 (bloqueo o cuota); se espera a la hora siguiente") from None
                ra = (e.response.headers.get("retry-after") or "").strip()
                wait = min(90, int(ra)) if ra.isdigit() else min(65, 20 * (n429 + 1))
                time.sleep(wait)
                n429 += 1

    def _fetch_feed(self, feed, url=None, *, filter_publish=True, extra=None):
        target = url or feed["url"]
        limit, offset, items, total, nbytes, ms, ids = int(feed.get("limit", 100)), 0, [], None, 0, 0, set()
        paginate = feed.get("paginate", True)  # False: el feed devuelve todo de una vez e ignora offset/limit (GRIDSERVE)
        pause = float(feed.get("pause_s", PAUSE_S)) if PAUSE_S > 0 else 0.0
        ops = set(feed.get("operators") or []) if filter_publish else set()  # cuenta compartida por varios operadores: solo los indicados
        for _ in range(MAX_PAGES):
            r = self._get_page(feed, target, {**(extra or {}), "offset": offset, "limit": limit} if paginate else extra)
            doc = json.loads(r.content)
            batch = doc.get("data", []) if isinstance(doc, dict) else doc
            nbytes += len(r.content); ms += r.latency_ms
            hdr = getattr(r, "headers", None) or {}
            if total is None and hdr.get("x-total-count"):
                total = int(hdr["x-total-count"])
            new_ids = {item.get("id") for item in batch} - ids
            ids |= new_ids  # la completitud cuenta lo recibido, publicado o no
            items += [item for item in batch if (not filter_publish or item.get("publish", True))
                      and (not ops or (item.get("operator") or {}).get("name") in ops)]
            offset += len(batch)
            if not paginate:
                break
            if total is None and not new_ids:  # defensa: la API ignora offset/limit y repite las mismas paginas
                break
            if not batch or (total is not None and offset >= total) or len(batch) < limit and total is None:
                break
            if pause:
                time.sleep(pause)
        if total is not None:
            got = len(ids)
            if got < MIN_COMPLETE * total:
                raise ValueError(f"feed {feed['id']}: barrido incompleto: {got} frente a X-Total-Count={total}")
        if ops and ids and not items:  # el operador cambio de nombre: mejor un fallo visible que dar por retirados todos sus puntos
            raise ValueError(f"feed {feed['id']}: ninguna de las {len(ids)} ubicaciones es de {sorted(ops)}")
        return items, nbytes, ms

    def _feeds(self):
        return [f for f in load_feeds() if f.get("enabled")]

    def _load(self, kind, extra=None):
        url_key = "tariffs_url" if kind == "tariffs" else "url"
        feeds = [f for f in self._feeds() if f.get(url_key)]
        if not feeds:
            raise RuntimeError(f"no hay ningun feed activo con {url_key} en connectors/uk_ocpi/feeds.yaml")
        items, nbytes, ms, seen = [], 0, 0, set()
        self.failed, errors = {}, []
        for i, feed in enumerate(feeds):
            fid = feed["id"]
            until = self._feed_cooldown(fid)
            if until:
                self.failed[fid] = f"en espera hasta {until:%H:%M} UTC"
                errors.append(RateLimited(f"{fid}: en espera por un 429/403 anterior hasta {until:%H:%M} UTC"))
                continue
            if i:
                time.sleep(PAUSE_S)
            try:
                got, nb, t = self._fetch_feed(feed, url=feed[url_key], filter_publish=(kind != "tariffs"), extra=extra)
            except Exception as e:  # un feed caido no tumba a los demas
                if isinstance(e, RateLimited):
                    self._set_feed_cooldown(fid)
                self.failed[fid] = f"{type(e).__name__}: {e}"[:140]
                errors.append(e)
                print(f"[uk_ocpi] feed {fid} fallido: {self.failed[fid]}")
                continue
            nbytes += nb; ms += t
            for item in got:  # un mismo punto/tarifa puede llegar por dos vias (operador y agregador): se conserva el primero
                key = (item.get("party_id"), item.get("id"))
                if key not in seen:
                    seen.add(key); item["_feed"] = fid; items.append(item)
        if len(self.failed) == len(feeds):
            raise errors[0]  # todos fallaron: la ejecucion falla con la causa original (tipo y status conservados)
        return items, _Res(nbytes, ms)

    # --- enfriamiento por feed ---
    def _cd_key(self, fid):
        return f"state/cooldown_{self.name}_{fid}.json"

    def _feed_cooldown(self, fid):
        raw = self.storage.get(self._cd_key(fid)) if self.storage is not None else None
        if not raw:
            return None
        until = datetime.fromisoformat(json.loads(raw)["until"])
        return until if datetime.now(timezone.utc) < until else None

    def _set_feed_cooldown(self, fid):
        if self.storage is None:
            return
        until = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1, minutes=1)
        self.storage.put(self._cd_key(fid), json.dumps({"until": until.isoformat()}).encode())

    # --- estado propio (JSON pequenos en state/) ---
    def _get_json(self, key):
        raw = self.storage.get(key) if self.storage is not None else None
        return json.loads(raw) if raw else None

    def _put_json(self, key, obj):
        if self.storage is None:
            return
        data = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        if self.storage.get(key) != data:
            self.storage.put(key, data)

    # --- capas ---
    def _reuse_previous(self, f, layer, owner, key):
        """Anade a `f.data` las filas de los operadores caidos tal como estaban en la ultima captura guardada (con su capture_date original):
        un operador que no responde no debe dejar sin catalogo ni tarifas a los demas. Sin mapa de propietarios no se puede saber que filas
        faltan, asi que no se escribe un catalogo parcial."""
        keys = [k for k in self.storage.list(f"{layer}/source={self.name}/") if k.endswith(f"/{layer}.parquet")] if self.storage is not None else []
        raw = self.storage.get(max(keys)) if keys else None
        if owner is None or raw is None:
            raise RuntimeError(f"capa {layer} incompleta (feeds fallidos: {', '.join(self.failed)}) y sin captura anterior que conservar; se reintenta")
        have = {key(r) for r in f.data}
        old = [r for r in S.read_parquet_bytes(raw) if owner.get(key(r)) in self.failed and key(r) not in have]
        f.data += old
        f.notes["warning"] = f"feeds fallidos: {self._why()}; {len(old)} filas de la captura anterior"
        return old

    def _why(self):
        return "; ".join(f"{k} ({v})" for k, v in self.failed.items())

    def fetch_static(self):
        f = super().fetch_static()
        if self.failed:
            self._reuse_previous(f, "static", self._get_json(OWNER_KEY), lambda r: r["evse_id"])
        return f

    def _tariffs(self, doc):
        self._tariff_feed = {f"{t.get('party_id')}|{t.get('id')}": t.get("_feed") for t in doc}
        return doc

    def fetch_tariffs(self):
        f = super().fetch_tariffs()
        owner, key = dict(self._tariff_feed), lambda r: f"{r['party_id']}|{r['tariff_id']}"
        if self.failed:
            before = self._get_json(TARIFF_OWNER_KEY)
            owner.update({key(r): before[key(r)] for r in self._reuse_previous(f, "tariffs", before, key)})
        self._put_json(TARIFF_OWNER_KEY, owner)
        return f

    def fetch_dynamic(self, now: datetime | None = None) -> Fetched:
        now = now or datetime.now(timezone.utc)
        doc, r = self._load("dynamic")
        last_ok = self._mark_feeds(now)
        out, owner = {}, {}
        for loc in self._locations(doc):
            for e in loc.get("evses") or []:
                eid = e.get("evse_id") or e.get("uid")
                if eid:
                    raw = e.get("status")
                    out[eid] = (self.normalize_status(raw), raw)
                    owner[eid] = loc.get("_feed")
        notes = {}
        if self.failed:
            kept, stale = self._carry_forward(out, owner, now, last_ok)
            notes["warning"] = f"feeds fallidos: {self._why()}; {kept} EVSE con el ultimo estado conocido, {stale} sin dato (UNKNOWN)"
        self._put_json(OWNER_KEY, owner)
        return Fetched(out, r.status, r.latency_ms, self._nb(r), notes)

    def _mark_feeds(self, now) -> dict:
        """Anota la hora del ultimo barrido correcto de cada operador activo y devuelve {feed: hora | None}."""
        old, new = self._get_json(FEEDS_KEY) or {}, {}
        for f in self._feeds():
            ok = (old.get(f["id"]) or {}).get("ok") if f["id"] in self.failed else now.isoformat()
            new[f["id"]] = {"name": f.get("name", f["id"]), "ok": ok}
        self._put_json(FEEDS_KEY, new)
        return {k: datetime.fromisoformat(v["ok"]) if v["ok"] else None for k, v in new.items()}

    def _carry_forward(self, out, owner, now, last_ok) -> tuple[int, int]:
        """EVSE de los operadores caidos -> (heredados, sin dato). Se conserva su ultimo estado durante MAX_INHERIT, para no emitir tombstones
        falsos por un corte breve; despues (o si no consta cuando respondio por ultima vez) pasan a UNKNOWN / `__STALE__`."""
        st = self.storage
        old_owner = self._get_json(OWNER_KEY)
        if not old_owner:
            raise RuntimeError(f"feeds fallidos ({', '.join(self.failed)}) y no hay {OWNER_KEY}: no se puede heredar su estado; se reintenta")
        fresh = {k for k in self.failed if last_ok.get(k) and now - last_ok[k] <= MAX_INHERIT}
        prev = cdc.load_state(st, cdc.part_prefix(self.name, self.country, now)) or \
            cdc.load_state(st, cdc.part_prefix(self.name, self.country, now - timedelta(days=1)))
        kept = stale = 0
        for eid, v in prev.items():
            fid = old_owner.get(eid)
            if eid in out or fid not in self.failed:
                continue
            owner[eid] = fid
            if fid in fresh:
                out[eid] = tuple(v[:2]); kept += 1
            else:
                out[eid] = (S.STATUS["UNKNOWN"], cdc.STALE_RAW); stale += 1
        return kept, stale
