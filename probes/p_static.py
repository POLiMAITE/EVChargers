"""Resume (solo recuentos) el catalogo de una fuente capturada en local: python probes/p_static.py <DATA_DIR>."""
import sys
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

for f in Path(sys.argv[1]).glob("static/**/*.parquet"):
    t = pq.ParquetFile(f).read().to_pylist()
    print(f.parent.parent.name, len(t), "filas")
    for c in ("current_type", "connector_types", "region"):
        print(" ", c, Counter(r[c] for r in t).most_common(10))
    for c in ("lat", "operator", "max_power_kw"):
        print(" ", c, "nulos:", sum(r[c] is None for r in t))
