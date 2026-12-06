"""Sonda de Corea del Sur (K-eco / data.go.kr). NO guarda nada: solo pide unas pocas filas y muestra lo que devuelve la API.

Uso (con la clave en .env como KR_API_KEY):   .venv/Scripts/python -X utf8 probes/kr_probe.py
Sirve para verificar, antes de activar la fuente: que la clave funciona, el significado real de `stat`, las unidades de la
potencia, el tamano total (totalCount) y el tiempo de respuesta.
"""
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import httpx
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = "https://apis.data.go.kr/B552584/EvCharger"


def main():
    key = (dotenv_values(Path(__file__).resolve().parent.parent / ".env").get("KR_API_KEY") or "").strip()
    if not key:
        sys.exit("Falta KR_API_KEY en .env (ver docs/KOREA_SETUP.md)")
    key = unquote(key) if "%" in key else key
    for op, extra in (("getChargerInfo", {}), ("getChargerStatus", {"period": 10})):
        t = time.time()
        r = httpx.get(f"{BASE}/{op}", params={"serviceKey": key, "pageNo": 1, "numOfRows": 200, **extra}, timeout=60)
        dt = time.time() - t
        print(f"\n=== {op}: HTTP {r.status_code}, {len(r.content)} bytes, {dt:.1f} s ===")
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            print(r.text[:500]); continue
        for tag in ("resultCode", "resultMsg", "returnReasonCode", "returnAuthMsg", "totalCount", "pageNo", "numOfRows"):
            v = root.findtext(f".//{tag}")
            if v is not None:
                print(f"  {tag}: {v}")
        items = root.findall(".//item")
        print(f"  filas recibidas: {len(items)}")
        if not items:
            continue
        print("  campos:", ", ".join(c.tag for c in items[0]))
        print("  primera fila:", {c.tag: (c.text or "").strip() for c in items[0]})
        print("  distribucion de `stat` (verificar el significado de cada codigo):", dict(Counter((i.findtext("stat") or "?") for i in items)))
        if items[0].find("output") is not None:
            print("  `output` (potencia) de las 10 primeras:", [i.findtext("output") for i in items[:10]])
        print("  powerType:", dict(Counter((i.findtext("powerType") or "?") for i in items)))
        print("  statUpdDt de ejemplo:", [i.findtext("statUpdDt") for i in items[:3]])
    print("\nSi todo cuadra con connectors/kr_ev/mapping.yaml, sigue docs/KOREA_SETUP.md (paso 4).")


if __name__ == "__main__":
    main()
