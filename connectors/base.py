"""Interfaz comun de conectores. Cada fuente es independiente; un fallo en una no afecta a las demas."""
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from core.schemas import STATUS


@dataclass
class Fetched:
    data: object                 # dynamic: {evse_id: (status_int, status_raw)} | static: list[dict]
    http_status: int = 200
    latency_ms: int = 0
    bytes_downloaded: int = 0
    notes: dict = field(default_factory=dict)
    state: dict = field(default_factory=dict)  # clave en storage -> bytes: jobs.run lo guarda SOLO si la capa se ha escrito bien (cursores de sincronizacion)


class Connector:
    name: str = ""
    country: str = ""
    layers: tuple = ()           # ("static",), ("dynamic", "static")...
    max_requests_per_hour: int | None = None
    budget_per_layer: bool = False  # True: max_requests_per_hour se cuenta por (fuente, capa); dinamico, estatico y tarifas no compiten por los mismos huecos
    confirm_missing: bool = False  # True: tombstone solo si el EVSE falta en dos barridos seguidos (feeds paginados sobre datos vivos)
    cooldown_on_429: bool = False  # True: un 429 bloquea las ejecuciones siguientes hasta la hora siguiente (cuota estricta)
    slow: bool = False           # True: fuente pesada/limitada; no entra en las ejecuciones por defecto (workflow propio, --sources)
    mapping_file: Path | None = None
    storage = None               # lo inyecta jobs.run.run_layer: conectores con estado propio (enfriamiento por feed, herencia de estado)

    def fetch_static(self) -> Fetched: raise NotImplementedError
    def fetch_dynamic(self) -> Fetched: raise NotImplementedError
    def fetch_tariffs(self) -> Fetched: raise NotImplementedError

    def status_map(self) -> dict:
        """Diccionario codigo original -> estado normalizado (trazabilidad cientifica)."""
        if not self.mapping_file:
            return {}
        if getattr(self, "_status_map_cache", None) is None:  # antes se releia el YAML por cada EVSE (16 s / 20k)
            self._status_map_cache = {str(k): v for k, v in
                                      yaml.safe_load(Path(self.mapping_file).read_text(encoding="utf-8"))["status"].items()}
        return self._status_map_cache

    def normalize_status(self, raw) -> int:
        norm = self.status_map().get(str(raw), "UNKNOWN")
        return STATUS[norm]
