"""Cliente HTTP con timeout, reintentos con backoff y limitador por fuente (estado persistido en Storage)."""
import json
import time
from datetime import datetime, timezone

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

UA = "ev-charging-research-datalogger/0.1 (academic study)"


class RateLimitExceeded(Exception):
    pass


class HttpStatusError(Exception):
    """Respuesta HTTP no valida (4xx). Lleva el codigo para registrarlo en ingestion_runs."""
    def __init__(self, status: int, url: str):
        super().__init__(f"HTTP {status} en {url}")
        self.status = status


class HttpResult:
    def __init__(self, content: bytes, status: int, latency_ms: int):
        self.content, self.status, self.latency_ms = content, status, latency_ms


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=20),
       retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)), reraise=True)
def _get(url, headers, params, timeout):
    t0 = time.perf_counter()
    with httpx.Client(follow_redirects=True, timeout=timeout) as c:
        r = c.get(url, headers={"User-Agent": UA, **(headers or {})}, params=params)
    if r.status_code >= 500 or r.status_code == 429:
        r.raise_for_status()  # reintentable
    if r.status_code >= 400:
        raise HttpStatusError(r.status_code, url)  # no reintentable; evita parsear paginas de error
    return HttpResult(r.content, r.status_code, int((time.perf_counter() - t0) * 1000))


def get(url, *, headers=None, params=None, timeout=120) -> HttpResult:
    return _get(url, headers, params, timeout)


def check_budget(storage, source: str, max_per_hour: int) -> None:
    """Limitador por ventana de 1h. El estado vive en storage porque en la nube cada ejecucion es efimera."""
    key = f"state/ratelimit_{source}.json"
    now = datetime.now(timezone.utc).timestamp()
    raw = storage.get(key)
    hits = [t for t in (json.loads(raw) if raw else []) if now - t < 3600]
    if len(hits) >= max_per_hour:
        raise RateLimitExceeded(f"{source}: {len(hits)}/{max_per_hour} peticiones en la ultima hora")
    hits.append(now)
    storage.put(key, json.dumps(hits).encode())
