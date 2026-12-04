"""Copia de seguridad del dataset de Hugging Face a una carpeta local (incremental): python -m jobs.backup [--dest D]

Descarga solo lo nuevo o cambiado (snapshot_download). Pensado para ejecutarse a mano cada mes y guardar la carpeta en
un disco externo o en otro servicio. Lee HF_REPO / HF_TOKEN de .env. Nunca escribe en el dataset.
"""
import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv


def main() -> int:
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=os.getenv("BACKUP_DIR", "./backup"))
    a = ap.parse_args()
    repo, token = os.getenv("HF_REPO"), os.getenv("HF_TOKEN")
    if not repo or not token:
        print("[backup] faltan HF_REPO / HF_TOKEN en .env")
        return 1
    from huggingface_hub import snapshot_download
    dest = Path(a.dest)
    dest.mkdir(parents=True, exist_ok=True)
    path = snapshot_download(repo_id=repo, repo_type="dataset", token=token, local_dir=str(dest))
    files = [p for p in Path(path).rglob("*") if p.is_file() and ".cache" not in p.parts]
    size = sum(p.stat().st_size for p in files)
    (dest / "BACKUP_INFO.txt").write_text(
        f"copia de {repo}\nfecha_utc={datetime.now(timezone.utc).isoformat()}\nficheros={len(files)}\nbytes={size}\n",
        encoding="utf-8")
    print(f"[backup] OK: {len(files)} ficheros, {size/1e6:.1f} MB en {dest.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
