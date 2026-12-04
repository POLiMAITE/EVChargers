"""NAP España (DGT/MITERD) DATEX II v3: puntos de recarga."""
import re
from _common import fetch
r = fetch("es_nap", "https://nap.dgt.es/datex2/v3/miterd/EnergyInfrastructureTablePublication/electrolineras.xml", timeout=120)
if r is not None and r.status_code == 200:
    x = r.text
    print("root:", x[:400].replace("\n", " "))
    for tag in ["energyInfrastructureSite", "refillPoint", "connector", "availabilityStatus", "operationalStatus",
                "energyRate", "tariff", "price", "openingHours", "publicationTime"]:
        print(f"  <{tag}> occurrences:", len(re.findall(rf"<(?:\w+:)?{tag}[\s>]", x, re.I)))
