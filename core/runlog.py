import uuid

from . import schemas as S


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def log_run(storage, rec: dict) -> None:
    ts = rec["ts_utc"]
    key = f"meta/ingestion_runs/date={ts:%Y-%m-%d}/{ts:%H%M%S}_{rec['source']}_{rec['layer']}_{rec['run_id']}.parquet"
    full = {k: rec.get(k) for k in S.RUNS.names}
    storage.put(key, S.to_parquet_bytes([full], S.RUNS))
