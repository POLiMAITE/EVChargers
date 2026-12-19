"""Copia de seguridad verificable del dataset de Hugging Face (incremental): python -m jobs.backup [--dest D] [--full-verify] [--verify-only]

- Descarga solo lo nuevo o cambiado (snapshot_download). La copia es de SOLO AÑADIR: nunca se borra nada local aunque Hugging Face lo borre
  (p. ej. `compact` sustituye events_*.parquet por events.parquet; los antiguos se conservan aqui).
- Usa HF_TOKEN_READ (token de solo lectura, acotado a HF_REPO) si existe; si no, HF_TOKEN. Nunca escribe en el dataset.
- `manifest.sha256.json`: ruta -> {bytes, mtime_ns, sha256}. Cada pasada comprueba que TODO lo del manifiesto anterior sigue en disco (superconjunto)
  y que no se ha corrompido (mismo tamano y fecha; con --full-verify se recalculan todos los SHA-256). Despues, una prueba de lectura con DuckDB
  del keyframe mas reciente. Salida: 0 correcto; 2 integridad; 3 lectura DuckDB; 1 error de configuracion/descarga.
- Aviso opcional: si HEALTHCHECK_URL (p. ej. https://hc-ping.com/<uuid>) esta definida, se hace ping al terminar bien y a <url>/fail si falla;
  configurar en Healthchecks.io periodo 24 h y gracia 12 h para recibir alerta si deja de correr.
Pensado para programarse a diario (schtasks en Windows / systemd timer en Linux, ver docs/BACKUP.md) y copiar la carpeta a un almacen externo cifrado.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

MANIFEST = "manifest.sha256.json"
# Inmutables una vez escritos: su tamano/SHA nunca debe cambiar (un cambio = corrupcion local). El resto (state/, runs.parquet, perfiles, static del
# mismo dia...) puede reescribirse legitimamente en origen: solo se exige que EXISTA y un cambio se informa sin tratarlo como error.
IMMUTABLE = re.compile(r"(^|/)(keyframe\.parquet|events_[^/]*\.parquet)$")
SKIP_NAMES = {MANIFEST, "BACKUP_INFO.txt"}


def _files(root: Path):
    for p in root.rglob("*"):
        if p.is_file() and ".cache" not in p.parts and p.name not in SKIP_NAMES:
            yield p


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest(root: Path) -> dict:
    p = root / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def verify_superset(root: Path, prev: dict, full: bool = False) -> tuple[list[str], list[str]]:
    """(problemas, cambiados). Problema: falta un fichero del manifiesto anterior, o un fichero INMUTABLE cambio de tamano (o de SHA con `full`).
    Cambiados: ficheros mutables cuyo contenido difiere (esperable: se reescriben en origen)."""
    problems, changed = [], []
    for rel, e in prev.items():
        p = root / rel
        if not p.exists():
            problems.append(f"falta {rel}")
            continue
        immutable = bool(IMMUTABLE.search(rel))
        if p.stat().st_size != e["bytes"]:
            (problems if immutable else changed).append(f"tamano distinto {rel}" if immutable else rel)
        elif full and _sha256(p) != e["sha256"]:
            (problems if immutable else changed).append(f"SHA-256 distinto {rel}" if immutable else rel)
    return problems, changed


def build_manifest(root: Path, prev: dict) -> dict:
    """Manifiesto actual: reutiliza el SHA de lo que no cambio (mismo tamano y mtime); calcula el de lo nuevo o modificado."""
    out = {}
    for p in _files(root):
        rel, st = p.relative_to(root).as_posix(), p.stat()
        e = prev.get(rel)
        if e and (IMMUTABLE.search(rel) or (e["bytes"] == st.st_size and e.get("mtime_ns") == st.st_mtime_ns)):
            out[rel] = e  # inmutables: nunca se recalcula (si cambiaron, verify_superset ya los marco); mutables sin cambios: se reutiliza el SHA
        else:
            out[rel] = dict(bytes=st.st_size, mtime_ns=st.st_mtime_ns, sha256=_sha256(p))
    return out


def smoke_test(root: Path) -> str:
    """Lee con DuckDB el keyframe mas reciente de la copia: demuestra que los parquet son legibles, no solo que existen."""
    import duckdb
    kfs = sorted(root.glob("dynamic/**/keyframe.parquet"), key=lambda p: p.parent.as_posix())
    if not kfs:
        raise RuntimeError("la copia no contiene ningun keyframe")
    con = duckdb.connect()
    try:
        n = con.execute("select count(*) from read_parquet(?)", [kfs[-1].as_posix()]).fetchone()[0]
    finally:
        con.close()
    if not n:
        raise RuntimeError(f"keyframe vacio: {kfs[-1]}")
    return f"{kfs[-1].relative_to(root).as_posix()}: {n} filas"


def _ping(suffix: str = ""):
    url = os.getenv("HEALTHCHECK_URL", "").strip()
    if not url:
        return
    try:
        import httpx
        httpx.get(url.rstrip("/") + suffix, timeout=15)
    except Exception as e:  # el aviso nunca debe romper la copia
        print(f"[backup] no se pudo avisar a Healthchecks: {type(e).__name__}")


def run(dest: Path, full: bool, verify_only: bool) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    prev = load_manifest(dest)
    if not verify_only:
        repo, token = os.getenv("HF_REPO"), os.getenv("HF_TOKEN_READ") or os.getenv("HF_TOKEN")
        if not repo or not token:
            print("[backup] faltan HF_REPO y HF_TOKEN_READ (o HF_TOKEN) en .env")
            return 1
        from huggingface_hub import snapshot_download
        snapshot_download(repo_id=repo, repo_type="dataset", token=token, local_dir=str(dest))
    problems, changed = verify_superset(dest, prev, full=full)
    if problems:
        print(f"[backup] INTEGRIDAD: {len(problems)} problema(s) frente al manifiesto anterior:")
        for p in problems[:20]:
            print("  -", p)
        return 2
    if changed:
        print(f"[backup] {len(changed)} fichero(s) mutable(s) reescrito(s) en origen (esperable): {', '.join(changed[:5])}{'...' if len(changed) > 5 else ''}")
    cur = build_manifest(dest, prev)
    try:
        info = smoke_test(dest)
    except Exception as e:
        print(f"[backup] LECTURA DuckDB fallo: {type(e).__name__}: {e}")
        return 3
    (dest / MANIFEST).write_text(json.dumps(cur, sort_keys=True, indent=0), encoding="utf-8")
    size = sum(e["bytes"] for e in cur.values())
    (dest / "BACKUP_INFO.txt").write_text(
        f"copia de {os.getenv('HF_REPO', '?')}\nfecha_utc={datetime.now(timezone.utc).isoformat()}\nficheros={len(cur)}\nbytes={size}\n"
        f"nuevos={len(set(cur) - set(prev))}\nverificacion={'completa (SHA-256)' if full else 'rapida (tamano)'}\nlectura_duckdb={info}\n", encoding="utf-8")
    print(f"[backup] OK: {len(cur)} ficheros ({len(set(cur) - set(prev))} nuevos), {size / 1e6:.1f} MB en {dest.resolve()} | {info}")
    return 0


def main(argv=None) -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.getenv("BACKUP_DIR", "./backup"))
    ap.add_argument("--full-verify", action="store_true", help="recalcula el SHA-256 de TODOS los ficheros (lento; recomendado semanal)")
    ap.add_argument("--verify-only", action="store_true", help="no descarga: solo verifica la copia local frente al manifiesto")
    a = ap.parse_args(argv)
    try:
        rc = run(Path(a.dest), a.full_verify, a.verify_only)
    except Exception as e:
        print(f"[backup] ERROR {type(e).__name__}: {e}")
        rc = 1
    _ping("" if rc == 0 else "/fail")
    return rc


if __name__ == "__main__":
    sys.exit(main())
