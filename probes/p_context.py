"""Open-Meteo historico (sin key) y ESIOS/ENTSO-E (si hay token en .env)."""
import os
from dotenv import load_dotenv
from _common import fetch
load_dotenv()
r = fetch("openmeteo", "https://archive-api.open-meteo.com/v1/archive",
          params={"latitude": 40.4, "longitude": -3.7, "start_date": "2026-11-01", "end_date": "2026-11-03",
                  "hourly": "temperature_2m,precipitation"})
if r is not None and r.status_code == 200: print("  hours:", len(r.json()["hourly"]["time"]))
tok = os.getenv("ESIOS_TOKEN")
if tok:
    fetch("esios", "https://api.esios.ree.es/indicators/1001",
          headers={"x-api-key": tok, "Accept": "application/json; application/vnd.esios-api-v2+json"},
          params={"start_date": "2026-12-01T00:00:00", "end_date": "2026-12-02T00:00:00"})
else:
    print("[esios] sin ESIOS_TOKEN en .env")
if not os.getenv("ENTSOE_TOKEN"): print("[entsoe] sin ENTSOE_TOKEN en .env")
