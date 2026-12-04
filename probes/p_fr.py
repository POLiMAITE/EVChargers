"""Francia IRVE consolidado (data.gouv.fr)."""
from _common import fetch
r = fetch("fr_irve", "https://www.data.gouv.fr/fr/datasets/r/eb76d20a-8501-400e-b336-d85724de5435", timeout=180)
if r is not None and r.status_code == 200:
    print(r.text[:700])
