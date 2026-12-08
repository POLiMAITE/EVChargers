"""Comprueba que el almacenamiento configurado funciona: python -m jobs.check [--read-only]
Escribe, lee y borra un objeto de prueba (salvo con --read-only) y muestra el recuento de ingestion_runs."""
import argparse
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

from core.storage import LocalStorage, get_storage


def main(argv=None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--read-only", action="store_true", help="solo comprueba lectura sin escribir ni borrar")
    a = ap.parse_args(argv)
    st = get_storage(read_only=a.read_only)
    kind = type(st).__name__
    if not a.read_only:
        key = "state/_healthcheck.txt"
        payload = datetime.now(timezone.utc).isoformat().encode()
        try:
            st.put(key, payload)
            st.flush()
            ok = st.get(key) == payload
            st.delete(key)
            st.flush()
        except Exception as e:
            print(f"[check] FALLO en almacenamiento {kind}: {type(e).__name__}: {e}")
            return 1
        print(f"[check] almacenamiento {kind}: escritura/lectura/borrado {'OK' if ok else 'FALLO'}")
    else:
        ok = True
        print(f"[check] almacenamiento {kind} (solo lectura): conexion OK")
    runs = st.list("meta/ingestion_runs/")
    print(f"[check] ficheros de ingestion_runs: {len(runs)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
