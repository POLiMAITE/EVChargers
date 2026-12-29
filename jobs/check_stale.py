"""python -m jobs.check_stale site_out/data/summary.json  -> codigo 1 si alguna fuente en vivo lleva demasiado sin captura."""
import json
import sys

MAX_STALE_MIN = 180


def main(path: str) -> int:
    s = json.load(open(path, encoding="utf-8"))
    bad = []
    for e in s["sources"] + s.get("watched", []):
        if not e.get("live"):
            continue
        m = e.get("stale_minutes")
        if m is None or m > max(MAX_STALE_MIN, 4 * e.get("cadence_min", 15)):
            bad.append(f"{e['name']}: " + ("sin captura correcta reciente" if m is None else f"{m} min sin captura") +
                       (f" (ultimo error: {e['last_error']})" if e.get("last_error") else ""))
    for src, err in (s.get("build_errors") or {}).items():  # fuente omitida de la web por datos corruptos: nunca en silencio
        bad.append(f"{src}: omitida de la web por error de construccion ({err})")
    if bad:
        print("ALERTA: fuentes atrasadas:\n  " + "\n  ".join(bad))
        return 1
    print("[check_stale] todas las fuentes en vivo estan al dia")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
