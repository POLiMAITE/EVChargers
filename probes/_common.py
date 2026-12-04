"""Helper compartido por los probes: GET con timeout, guarda respuesta cruda y resume."""
import time
from datetime import datetime, timezone
from pathlib import Path
import httpx

OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
UA = "ev-charging-research-probe/0.1 (academic study)"

def fetch(name, url, *, headers=None, params=None, timeout=60, save=True):
    t0 = time.perf_counter()
    h = {"User-Agent": UA, **(headers or {})}
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout) as c:
            r = c.get(url, headers=h, params=params)
    except Exception as e:
        print(f"[{name}] ERROR {type(e).__name__}: {e}")
        return None
    ms = int((time.perf_counter() - t0) * 1000)
    body = r.content
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ct = r.headers.get("content-type", "")
    ext = "json" if "json" in ct else ("xml" if "xml" in ct else "bin")
    path = None
    if save:
        path = OUT / f"{name}_{ts}.{ext}"
        path.write_bytes(body)
    print(f"[{name}] HTTP {r.status_code} {ms}ms {len(body)/1024:.0f}KB type={ct} "
          f"last-mod={r.headers.get('last-modified')} -> {path.name if path else '-'}")
    for k in ("x-ratelimit-remaining", "x-ratelimit-limit", "retry-after"):
        if k in r.headers: print(f"   {k}: {r.headers[k]}")
    return r
