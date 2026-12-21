"""Cliente HTTP con timeout, reintentos con backoff y limitador por fuente (estado persistido en Storage)."""
import json
import time
from datetime import datetime, timezone

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from core.redact import sanitize_text

UA = "ev-charging-research-datalogger/0.1 (academic study)"


class RateLimitExceeded(Exception):
    pass


class HttpStatusError(Exception):
    """Respuesta HTTP no valida (4xx). Lleva el codigo para registrarlo en ingestion_runs."""
    def __init__(self, status: int, url: str):
        try:
            clean = str(httpx.URL(url).copy_with(query=None))
        except Exception:
            clean = sanitize_text(url)
        super().__init__(f"HTTP {status} en {clean}")
        self.status = status


class HttpResult:
    def __init__(self, content: bytes, status: int, latency_ms: int, headers: dict | None = None):
        self.content, self.status, self.latency_ms = content, status, latency_ms
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}  # nombres en minusculas (X-Total-Count, Link...)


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
    return HttpResult(r.content, r.status_code, int((time.perf_counter() - t0) * 1000), dict(r.headers))


def stream_to_file(url, dest, *, headers=None, max_bytes: int = 200_000_000, attempts: int = 3) -> HttpResult:
    """Descarga `url` a `dest` por trozos, sin cargar el cuerpo en RAM (ficheros > 20 MB, regla del proyecto). Corta si supera `max_bytes`.
    Reintenta 429/5xx y errores de red con espera creciente; un 4xx no se reintenta. Los errores llevan la URL SIN query (como `get`).
    Devuelve un HttpResult sin contenido; `.nbytes` = bytes escritos."""
    clean = str(httpx.URL(url).copy_with(query=None))
    last = None
    for n in range(max(1, attempts)):
        t0, total = time.perf_counter(), 0
        try:
            with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(connect=15, read=60, write=30, pool=15)) as c:
                with c.stream("GET", url, headers={"User-Agent": UA, **(headers or {})}) as r:
                    if r.status_code >= 400:
                        if r.status_code == 429 or r.status_code >= 500:
                            last = HttpStatusError(r.status_code, clean)
                            raise httpx.TransportError("transitorio")  # reintento
                        raise HttpStatusError(r.status_code, clean)
                    with open(dest, "wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            total += len(chunk)
                            if total > max_bytes:
                                raise ValueError(f"descarga de {clean} supera el maximo permitido ({max_bytes} bytes)")
                            f.write(chunk)
                    res = HttpResult(b"", r.status_code, int((time.perf_counter() - t0) * 1000), dict(r.headers))
                    res.nbytes = total
                    return res
        except httpx.TransportError as e:
            last = last if isinstance(last, HttpStatusError) else e
            if n == attempts - 1:
                break
            time.sleep(min(60, 5 * 3 ** n))
    if isinstance(last, HttpStatusError):
        raise last
    raise httpx.TransportError(f"descarga fallida de {clean}: {type(last).__name__}") from None


def get(url, *, headers=None, params=None, timeout=120, retries=3) -> HttpResult:
    """retries = intentos totales. Una fuente con su propio bucle de reintentos (p. ej. Alemania ante 429) pasa retries=1
    para no multiplicar las peticiones contra una API con limite de uso estricto."""
    sanitized_err = None
    try:
        if retries == 3:
            return _get(url, headers, params, timeout)
        return _get.retry_with(stop=stop_after_attempt(max(1, retries)))(url, headers, params, timeout)
    except httpx.HTTPStatusError as e:
        clean_url = e.request.url.copy_with(query=None)
        clean_req = httpx.Request(e.request.method, clean_url)
        clean_resp = httpx.Response(status_code=e.response.status_code, headers=e.response.headers, request=clean_req)
        sanitized_err = httpx.HTTPStatusError(f"HTTP {e.response.status_code} en {clean_url}",
                                              request=clean_req, response=clean_resp)
    raise sanitized_err


def check_budget(storage, source: str, max_per_hour: int, layer: str | None = None) -> None:
    """Limitador por ventana de 1h. El estado vive en storage porque en la nube cada ejecucion es efimera.
    layer=None: un contador por fuente (REVE, Corea); layer="static"...: un contador por (fuente, capa)."""
    key = f"state/ratelimit_{source}_{layer}.json" if layer else f"state/ratelimit_{source}.json"
    now = datetime.now(timezone.utc).timestamp()
    raw = storage.get(key)
    hits = [t for t in (json.loads(raw) if raw else []) if now - t < 3600]
    if len(hits) >= max_per_hour:
        raise RateLimitExceeded(f"{source}: {len(hits)}/{max_per_hour} peticiones en la ultima hora")
    hits.append(now)
    storage.put(key, json.dumps(hits).encode())
