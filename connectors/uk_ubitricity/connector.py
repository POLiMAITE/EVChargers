"""Reino Unido, Ubitricity (~12.600 ubicaciones): fuente aparte de `uk_ocpi` porque un barrido completo son 127 paginas con limite por minuto.

Estado: se piden solo los cambios (`date_from`) y se aplican sobre el ultimo estado conocido; cada FULL_EVERY se hace un barrido completo,
que es el unico que retira puntos desaparecidos. Catalogo y tarifas: barrido completo diario. El feed se define en uk_ocpi/feeds.yaml.
"""
import json
from datetime import datetime, timedelta, timezone

from connectors.base import Fetched
from connectors.uk_ocpi.connector import UkOcpi, load_feeds
from core import cdc

SYNC_KEY = "state/uk_ubitricity_sync.json"  # {"since": inicio del ultimo barrido, "full": inicio del ultimo completo}
FULL_EVERY = timedelta(hours=24)
OVERLAP = timedelta(minutes=10)


class UkUbitricity(UkOcpi):
    name = "uk_ubitricity"
    confirm_missing = False  # el delta hereda el estado anterior: la segunda falta nunca llegaria; el completo ya exige X-Total-Count

    def _feeds(self):
        return [f for f in load_feeds() if f["id"] == "ubitricity"]  # `enabled: false` solo afecta a uk_ocpi

    def _statuses(self, locations):
        out = {}
        for loc in self._locations(locations):
            for e in loc.get("evses") or []:
                eid = e.get("evse_id") or e.get("uid")
                if eid:
                    out[eid] = (self.normalize_status(e.get("status")), e.get("status"))
        return out

    def _previous(self, now):
        st = self.storage
        if st is None:
            return {}
        return cdc.load_state(st, cdc.part_prefix(self.name, self.country, now)) or \
            cdc.load_state(st, cdc.part_prefix(self.name, self.country, now - timedelta(days=1)))

    def fetch_dynamic(self, now: datetime | None = None) -> Fetched:
        now = now or datetime.now(timezone.utc)
        raw = self.storage.get(SYNC_KEY) if self.storage is not None else None
        sync = json.loads(raw) if raw else {}
        prev = self._previous(now)
        delta = bool(prev) and "full" in sync and now - datetime.fromisoformat(sync["full"]) < FULL_EVERY
        extra = None
        if delta:
            since = datetime.fromisoformat(sync["since"]) - OVERLAP
            extra = {"date_from": since.strftime("%Y-%m-%dT%H:%M:%SZ")}
        doc, r = self._load("dynamic", extra=extra)
        changes = self._statuses(doc)
        if not delta and not changes:  # no se anota como hecho un barrido completo que no trae nada
            raise ValueError("respuesta vacia")
        out = {**{k: tuple(v[:2]) for k, v in prev.items()}, **changes} if delta else changes
        if self.storage is not None:
            self.storage.put(SYNC_KEY, json.dumps({"since": now.isoformat(), "full": sync["full"] if delta else now.isoformat()}).encode())
        return Fetched(out, r.status, r.latency_ms, self._nb(r), {"delta": delta, "changed": len(changes)})
