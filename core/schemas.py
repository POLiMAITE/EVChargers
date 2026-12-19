"""Esquemas Parquet y estados normalizados."""
import io
import pyarrow as pa
import pyarrow.parquet as pq

# Estados normalizados (int8 en disco). Ver DATA_DICTIONARY.md
STATUS = {"UNKNOWN": 0, "AVAILABLE": 1, "OCCUPIED": 2, "OUT_OF_ORDER": 3, "RESERVED": 4, "CHARGING": 5, "OPERATIONAL": 6}
STATUS_NAME = {v: k for k, v in STATUS.items()}

EVENTS = pa.schema([("evse_id", pa.string()), ("ts_utc", pa.timestamp("s", tz="UTC")),
                    ("status", pa.int8()), ("status_raw", pa.string()), ("run_id", pa.string()),
                    ("src_ts_utc", pa.timestamp("s", tz="UTC"))])  # opcional: instante del ultimo cambio que declara la FUENTE (es_reve, ch_ichtanke)
STATIC = pa.schema([
    ("source", pa.string()), ("country", pa.string()), ("station_id", pa.string()), ("evse_id", pa.string()),
    ("lat", pa.float64()), ("lon", pa.float64()), ("operator", pa.string()), ("address", pa.string()),
    ("postcode", pa.string()), ("municipality", pa.string()), ("region", pa.string()),
    ("max_power_kw", pa.float32()), ("current_type", pa.string()), ("connector_types", pa.string()),
    ("access_24h", pa.bool_()), ("tariff_ids", pa.string()), ("capture_date", pa.date32())])
TARIFFS = pa.schema([
    ("source", pa.string()), ("tariff_id", pa.string()), ("party_id", pa.string()), ("currency", pa.string()),
    ("price_energy_kwh", pa.float64()), ("price_time_h", pa.float64()), ("price_flat", pa.float64()),
    ("has_time_windows", pa.bool_()), ("tax_included", pa.string()), ("elements_json", pa.string()), ("capture_date", pa.date32())])
RUNS = pa.schema([
    ("run_id", pa.string()), ("ts_utc", pa.timestamp("s", tz="UTC")), ("source", pa.string()),
    ("layer", pa.string()), ("ok", pa.bool_()), ("latency_ms", pa.int32()), ("http_status", pa.int32()),
    ("records", pa.int32()), ("pct_null", pa.float32()), ("pct_unknown", pa.float32()),
    ("events_written", pa.int32()), ("bytes_downloaded", pa.int64()), ("n_dups", pa.int32()),
    ("n_invalid", pa.int32()), ("error", pa.string())])


PRICE = pa.schema([("zone", pa.string()), ("ts_utc", pa.timestamp("s", tz="UTC")), ("price_eur_mwh", pa.float64()),
                   ("resolution_min", pa.int16())])
WEATHER = pa.schema([("location", pa.string()), ("country", pa.string()), ("ts_utc", pa.timestamp("s", tz="UTC")),
                     ("temp_c", pa.float32()), ("precip_mm", pa.float32()), ("wind_kmh", pa.float32())])


def to_parquet_bytes(rows: list[dict], schema: pa.Schema) -> bytes:
    # Algunas fuentes mandan a veces un numero donde el esquema espera texto (p. ej. codigo postal en Suiza): se convierte
    # a texto en vez de perder el dia entero de captura.
    str_cols = [f.name for f in schema if pa.types.is_string(f.type)]
    for r in rows:
        for c in str_cols:
            v = r.get(c)
            if v is not None and not isinstance(v, str):
                r[c] = str(v)
    table = pa.Table.from_pylist(rows, schema=schema)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd", compression_level=9, use_dictionary=True)
    return buf.getvalue()


def read_parquet_bytes(data: bytes) -> list[dict]:
    return pq.read_table(io.BytesIO(data)).to_pylist()
