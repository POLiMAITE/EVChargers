"""Sonda de NOBIL API v3 (Noruega y Suecia, CC BY 4.0).

Pide una muestra minima: estadisticas agregadas + datadump JSON de NOR y SWE para inspeccionar esquema,
atributos, codigos de estado/disponibilidad y tamano real. Nunca imprime la clave.

Uso:  .venv\\Scripts\\python -X utf8 probes\\nobil_probe.py
"""
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
from core.http import UA  # noqa: E402

KEY = os.getenv("NOBIL_API_KEY", "").strip()
if not KEY:
    sys.exit("Falta NOBIL_API_KEY en .env")

OUT = ROOT / "probes" / "out"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    h = {"User-Agent": UA, "Accept": "application/json"}
    for cc in ("NOR", "SWE"):
        t = time.time()
        r = httpx.get(
            "https://nobil.no/api/server/datadump.php",
            params={"apikey": KEY, "countrycode": cc, "format": "json", "file": "false"},
            headers=h,
            timeout=120,
        )
        dt = time.time() - t
        print(f"\n=== NOBIL datadump {cc} ===")
        print(f"  HTTP {r.status_code}, {len(r.content):,} bytes, {dt:.1f} s, ct={r.headers.get('content-type')}")
        if r.status_code != 200:
            print("  body:", r.text[:300])
            continue
        doc = r.json()
        print("  top keys:", list(doc.keys()))
        stations = doc.get("chargerstations", [])
        print(f"  stations: {len(stations)}")
        land_codes = Counter()
        st_statuses = Counter()
        avail_present = 0
        total_pts = 0
        conn_keys = Counter()
        st_attr_names = Counter()
        conn_attr_names = Counter()
        caps = Counter()
        conns = Counter()
        rt_vals = Counter()
        access_vals = Counter()
        avail_attr_vals = Counter()
        evse_uid_count = 0

        for s in stations:
            csmd = s.get("csmd", {})
            land_codes[csmd.get("Land_code")] += 1
            st_statuses[csmd.get("Station_status")] += 1
            npts = csmd.get("Number_charging_points") or 0
            try:
                total_pts += int(npts)
            except Exception:
                pass
            if csmd.get("Available_charging_points") is not None:
                avail_present += 1
            attr = s.get("attr") or {}
            st = attr.get("st") or {}
            for k, v in (st.items() if isinstance(st, dict) else []):
                if isinstance(v, dict):
                    st_attr_names[f"{k}:{v.get('attrname')}"] += 1
                    if str(k) == "21":
                        rt_vals[v.get("trans")] += 1
                    if str(k) == "2":
                        avail_attr_vals[v.get("trans")] += 1
            conn = attr.get("conn") or {}
            if isinstance(conn, dict):
                for cid, cdict in conn.items():
                    if not isinstance(cdict, dict):
                        continue
                    for ak, av in cdict.items():
                        if isinstance(av, dict):
                            conn_attr_names[f"{ak}:{av.get('attrname')}"] += 1
                            if str(ak) == "5":
                                caps[av.get("trans")] += 1
                            elif str(ak) == "4":
                                conns[av.get("trans")] += 1
                            elif str(ak) == "1":
                                access_vals[av.get("trans")] += 1
                            elif "uid" in str(av.get("attrname", "")).lower() or "evse" in str(av.get("attrname", "")).lower():
                                evse_uid_count += 1
                            conn_keys[ak] += 1

        print("  Land_code:", dict(land_codes))
        print("  Station_status:", dict(st_statuses))
        print(f"  Sum Number_charging_points: {total_pts}, Available_charging_points non-null: {avail_present}")
        print("  Real-time info (st.21):", dict(rt_vals))
        print("  Availability (st.2):", dict(avail_attr_vals))
        print("  Top st attrs:", st_attr_names.most_common(12))
        print("  Top conn attrs:", conn_attr_names.most_common(15))
        print("  Top capacities (conn.5):", caps.most_common(15))
        print("  Top connectors (conn.4):", conns.most_common(12))
        print("  Accessibility (conn.1):", dict(access_vals))
        print(f"  evse/uid attr occurrences: {evse_uid_count}")
        if stations:
            sample = stations[:2]
            (OUT / f"nobil_{cc.lower()}_sample.json").write_text(
                json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print("  sample csmd keys:", list(stations[0].get("csmd", {}).keys()))


if __name__ == "__main__":
    main()
