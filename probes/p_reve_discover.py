"""Descubre endpoints de mapareve.es leyendo el HTML y los bundles JS."""
import re
from _common import fetch
r = fetch("reve_home", "https://www.mapareve.es/")
if r is not None:
    html = r.text
    print("HTML len", len(html))
    scripts = re.findall(r'src="([^"]+\.js[^"]*)"', html)
    print("scripts:", scripts[:15])
    for s in scripts[:8]:
        url = s if s.startswith("http") else "https://www.mapareve.es/" + s.lstrip("/")
        rr = fetch("reve_js", url, save=False)
        if rr is not None and rr.status_code == 200:
            hits = set(re.findall(r'https?://[^"\'\s`]+(?:api|rest|ws|json|geo)[^"\'\s`]*', rr.text, re.I))
            hits |= set(re.findall(r'["\'`](/(?:api|rest|ws)[^"\'`\s]*)', rr.text, re.I))
            for h in sorted(hits)[:25]: print("   ", h)
