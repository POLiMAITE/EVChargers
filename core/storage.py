"""Almacenamiento intercambiable: disco local o S3-compatible (Cloudflare R2, Backblaze B2, AWS S3)."""
from __future__ import annotations
import os
import time
from pathlib import Path


class Storage:
    def put(self, key: str, data: bytes) -> None: raise NotImplementedError
    def get(self, key: str) -> bytes | None: raise NotImplementedError
    def list(self, prefix: str) -> list[str]: raise NotImplementedError
    def delete(self, key: str) -> None: raise NotImplementedError
    def exists(self, key: str) -> bool: return self.get(key) is not None
    def flush(self) -> None: pass


class LocalStorage(Storage):
    def __init__(self, root: str):
        self.root = Path(root)

    def _p(self, key): return self.root / key

    def put(self, key, data):
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(data)
        for intento in range(6):  # Windows: un antivirus o el indexador pueden retener el fichero un instante (PermissionError al renombrar)
            try:
                tmp.replace(p)
                return
            except PermissionError:
                if intento == 5:
                    raise
                time.sleep(0.05 * (intento + 1))

    def get(self, key):
        p = self._p(key)
        return p.read_bytes() if p.exists() else None

    def list(self, prefix):
        out = []
        for p in self.root.rglob("*"):
            if p.is_file():
                rel = str(p.relative_to(self.root)).replace("\\", "/")
                if rel.startswith(prefix):
                    out.append(rel)
        return sorted(out)

    def delete(self, key):
        p = self._p(key)
        if p.exists():
            p.unlink()


class S3Storage(Storage):
    def __init__(self, bucket, endpoint, key_id, secret, prefix=""):
        import boto3
        from botocore.config import Config
        self.bucket, self.prefix = bucket, prefix.strip("/")
        self.c = boto3.client("s3", endpoint_url=endpoint or None, aws_access_key_id=key_id,
                              aws_secret_access_key=secret, region_name="auto",
                              config=Config(retries={"max_attempts": 5, "mode": "standard"}))

    def _k(self, key): return f"{self.prefix}/{key}" if self.prefix else key

    def put(self, key, data): self.c.put_object(Bucket=self.bucket, Key=self._k(key), Body=data)

    def get(self, key):
        from botocore.exceptions import ClientError
        try:
            return self.c.get_object(Bucket=self.bucket, Key=self._k(key))["Body"].read()
        except ClientError as e:
            if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
                return None
            raise

    def list(self, prefix):
        out, token = [], None
        strip = len(self.prefix) + 1 if self.prefix else 0
        while True:
            kw = dict(Bucket=self.bucket, Prefix=self._k(prefix))
            if token:
                kw["ContinuationToken"] = token
            r = self.c.list_objects_v2(**kw)
            out += [o["Key"][strip:] for o in r.get("Contents", [])]
            if not r.get("IsTruncated"):
                return sorted(out)
            token = r["NextContinuationToken"]

    def delete(self, key): self.c.delete_object(Bucket=self.bucket, Key=self._k(key))


class HFStorage(Storage):
    """Dataset privado de Hugging Face. Las escrituras se acumulan y se envian en UN commit por ejecucion (flush)."""

    MAX_OPS = 80  # la doc de HF recomienda 50-100 ficheros por commit

    def __init__(self, repo_id: str, token: str, private: bool = True, api=None, read_only: bool = False):
        from huggingface_hub import HfApi
        self.repo, self.token, self.read_only = repo_id, token, read_only
        self.api = api or HfApi(token=token)
        self.pending: dict[str, bytes | None] = {}   # None = borrar
        if api is None and not read_only:
            self.api.create_repo(repo_id, repo_type="dataset", private=private, exist_ok=True)

    def _require_writable(self):
        if self.read_only:
            raise PermissionError("HFStorage en modo solo lectura: operacion de escritura prohibida")

    def put(self, key, data):
        self._require_writable()
        self.pending[key] = data

    def delete(self, key):
        self._require_writable()
        self.pending[key] = None

    def get(self, key):
        if key in self.pending:
            return self.pending[key]
        return self._download(key)

    def _download(self, key):
        import time
        import httpx
        url = f"https://huggingface.co/datasets/{self.repo}/resolve/main/{key}"
        for attempt in range(4):
            try:
                r = httpx.get(url, headers={"Authorization": f"Bearer {self.token}"}, follow_redirects=True, timeout=120)
                if r.status_code == 404:
                    if r.headers.get("x-error-code") == "RepoNotFound":  # sin acceso al repositorio: no es «el fichero no existe»
                        raise PermissionError(f"Hugging Face: repositorio {self.repo} inexistente o sin acceso con este token")
                    return None
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError("transitorio", request=r.request, response=r)
                r.raise_for_status()
                return r.content
            except (httpx.TransportError, httpx.HTTPStatusError):
                if attempt == 3:
                    raise
                time.sleep(2 ** (attempt + 1))

    def exists(self, key):
        return key in self.list(key) if key not in self.pending else self.pending[key] is not None

    def list(self, prefix):
        from huggingface_hub.utils import EntryNotFoundError
        folder = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
        found = set()
        try:
            for it in self.api.list_repo_tree(self.repo, repo_type="dataset", path_in_repo=folder or None, recursive=True):
                if hasattr(it, "size") and it.path.startswith(prefix):
                    found.add(it.path)
        except EntryNotFoundError:
            pass  # la carpeta aun no existe. RepositoryNotFoundError (token sin acceso) se propaga: tratarlo como «vacio» publicaria una web sin datos
        for k, v in self.pending.items():
            if k.startswith(prefix):
                (found.add if v is not None else found.discard)(k)
        return sorted(found)

    def flush(self, message: str = "datalogger update"):
        self._require_writable()
        if not self.pending:
            return
        from huggingface_hub import CommitOperationAdd, CommitOperationDelete
        # altas antes que borrados (compact/cdc fusionan: si un lote falla a medias, nunca falta el fichero fusionado)
        keys = sorted(self.pending, key=lambda k: self.pending[k] is None)
        ops = [(k, CommitOperationAdd(k, self.pending[k]) if self.pending[k] is not None else CommitOperationDelete(k)) for k in keys]
        for i in range(0, len(ops), self.MAX_OPS):
            chunk = ops[i:i + self.MAX_OPS]
            self._commit([op for _, op in chunk], f"{message} ({i // self.MAX_OPS + 1})")
            for k, _ in chunk:  # lo ya confirmado sale de `pending`: un reintento posterior no repite lotes hechos
                self.pending.pop(k, None)

    def _commit(self, ops, message, attempts: int = 5):
        """create_commit con reintentos ante 429/5xx y errores de red (backoff exponencial con jitter). Perder un flush entero
        perderia eventos, ingestion_runs y estado de cuota/enfriamiento (un 429 de REVE sin su cooldown). Un 4xx distinto de 429 no se reintenta."""
        import random
        import time
        import httpx
        for n in range(attempts):
            try:
                return self.api.create_commit(self.repo, ops, repo_type="dataset", commit_message=message)
            except Exception as e:
                code = getattr(getattr(e, "response", None), "status_code", None)
                transient = code in (429, 500, 502, 503, 504) or isinstance(e, (httpx.TransportError, ConnectionError, TimeoutError))
                if not transient or n == attempts - 1:
                    raise
                wait = min(90.0, 3 * 2 ** n) * (0.5 + random.random() / 2)
                print(f"[hf] commit fallido ({code or type(e).__name__}); reintento {n + 1}/{attempts - 1} en {wait:.0f}s")
                time.sleep(wait)


def get_storage(read_only: bool = False) -> Storage:
    if os.getenv("LOCAL_ONLY") == "1":  # pruebas: ignora HF/S3 aunque .env los defina
        return LocalStorage(os.getenv("DATA_DIR", "./data"))
    ro = read_only or os.getenv("HF_READ_ONLY") == "1"
    hf_token = (os.getenv("HF_TOKEN_READ") or os.getenv("HF_TOKEN")) if ro else os.getenv("HF_TOKEN")
    if hf_token and os.getenv("HF_REPO"):
        return HFStorage(os.environ["HF_REPO"], hf_token, read_only=ro)
    if os.getenv("S3_BUCKET"):
        return S3Storage(os.environ["S3_BUCKET"], os.getenv("S3_ENDPOINT", ""), os.environ["S3_KEY_ID"],
                         os.environ["S3_SECRET"], os.getenv("S3_PREFIX", ""))
    if os.getenv("GITHUB_ACTIONS") == "true" or os.getenv("REQUIRE_REMOTE_STORAGE") == "1":
        # En CI el disco es efimero: escribir en local perderia los datos en silencio.
        raise RuntimeError("Almacenamiento remoto no configurado: faltan los secretos HF_REPO / HF_TOKEN "
                           "(Settings > Secrets and variables > Actions) o llegan vacios.")
    return LocalStorage(os.getenv("DATA_DIR", "./data"))
