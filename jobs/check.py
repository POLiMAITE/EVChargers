"""Comprueba que el almacenamiento configurado funciona: python -m jobs.check
Escribe, lee y borra un objeto de prueba y muestra el ultimo resumen de ingestion_runs si existe."""
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv

from core.storage import LocalStorage, get_storage


def main() -> int:
    load_dotenv()
    st = get_storage()
    kind = type(st).__name__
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
    runs = st.list("meta/ingestion_runs/")
    print(f"[check] ficheros de ingestion_runs: {len(runs)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
