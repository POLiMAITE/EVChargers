"""Limpieza minima y explicita de filas estaticas antes de guardarlas (rigor cientifico: se cuenta lo que se descarta)."""

# Cajas geograficas generosas (lat_min, lat_max, lon_min, lon_max) para descartar coordenadas absurdas de la fuente
# (p. ej. puntos neerlandeses en EE. UU., (0,0) o (90,135)). Francia y Espana no se acotan: tienen territorios de ultramar.
BBOX = {"NL": (50.7, 53.7, 3.2, 7.3), "IE": (51.2, 55.5, -10.8, -5.3), "FI": (59.5, 70.2, 19.0, 32.0),
        "LT": (53.8, 56.5, 20.8, 26.9), "LU": (49.4, 50.2, 5.7, 6.55), "AT": (46.3, 49.05, 9.45, 17.2), "PL": (49.0, 54.9, 14.1, 24.2), "DE": (46.3, 55.2, 5.5, 17.2),  # DE incluye algun operador austriaco
        "CH": (45.7, 47.9, 5.9, 10.6), "KR": (33.0, 38.7, 124.5, 131.95),
        "GB": (49.8, 60.95, -8.7, 1.85),  # GB incluye Irlanda del Norte; no las Islas del Canal
        "DK": (54.4, 57.85, 7.9, 15.3),
        "NO": (57.8, 71.3, 4.4, 31.3), "SE": (55.2, 69.2, 10.8, 24.3)}
# paises con mas de una caja: territorios de ultramar fuera de Europa (Polinesia, Reunion, Caledonia...) quedan fuera del mapa
BOXES = {"FR": [(41.2, 51.3, -5.3, 9.7)],  # Francia metropolitana y Corcega
         "PT": [(36.8, 42.2, -9.6, -6.1), (32.3, 33.2, -17.35, -16.2), (36.8, 39.8, -31.35, -24.9)],  # continente, Madeira, Azores
         "ES": [(35.8, 43.9, -9.5, 4.5),  # peninsula y Baleares
                (27.5, 29.6, -18.4, -13.2),  # Canarias
                (35.2, 35.95, -5.5, -2.8)]}  # Ceuta y Melilla


def coord_ok(country, lat, lon) -> bool:
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return False
    if country in BOXES:
        return any(b[0] <= lat <= b[1] and b[2] <= lon <= b[3] for b in BOXES[country])
    b = BBOX.get(country)
    if b is None:
        return -90 <= lat <= 90 and -180 <= lon <= 180
    return b[0] <= lat <= b[1] and b[2] <= lon <= b[3]


MAX_POWER_KW = 1500.0  # por encima suele ser un error de unidades (W guardados como kW); MCS camiones ~3.75 MW es excepcional


def clean_static(rows: list[dict]):
    """Devuelve (filas_limpias, n_duplicados_eliminados, n_valores_invalidos).
    - evse_id duplicado: se conserva la primera aparicion.
    - max_power_kw fuera de (0, 1500] -> None (no se adivina la unidad).
    - lat/lon fuera de rango o fuera de la caja del pais -> None."""
    seen, out, dups, bad = set(), [], 0, 0
    for r in rows:
        eid = r.get("evse_id")
        if eid is None or eid in seen:
            dups += 1
            continue
        seen.add(eid)
        kw = r.get("max_power_kw")
        if kw is not None and not (0 < kw <= MAX_POWER_KW):
            r["max_power_kw"] = None
            bad += 1
        lat, lon = r.get("lat"), r.get("lon")
        if (lat is not None or lon is not None) and not coord_ok(r.get("country"), lat, lon):
            r["lat"] = r["lon"] = None
            bad += 1
        out.append(r)
    return out, dups, bad


def isolated_mask(coords, km: float = 100.0):
    """True para los puntos sin ningun otro punto a menos de `km` km (en cualquier fuente). Atrapa errores de coordenadas
    que caen dentro de la caja de un pais pero en pleno mar (p. ej. un punto frances en el golfo de Vizcaya).
    Exentos: Laponia (lat >= 66) y Ceuta/Melilla, que son legitimos y estan lejos de todo."""
    import math
    fine = {}  # via rapida: celdas de 0,1 grados (~10 km); casi todos los puntos tienen vecino en su celda o las contiguas
    for i, (la, lo) in enumerate(coords):
        fine.setdefault((int(la // 0.1), int(lo // 0.1)), []).append(i)
    out = [False] * len(coords)
    slow = []
    for i, (la, lo) in enumerate(coords):
        a, b = int(la // 0.1), int(lo // 0.1)
        if any(j != i for di in (-1, 0, 1) for dj in (-1, 0, 1) for j in fine.get((a + di, b + dj), ())):
            continue
        slow.append(i)
    if not slow:
        return out
    cell = km / 111.0
    coarse = {}
    for i, (la, lo) in enumerate(coords):
        coarse.setdefault((int(la // cell), int(lo // cell)), []).append(i)
    for i in slow:
        la, lo = coords[i]
        if la >= 66 or (35.2 <= la <= 35.95 and -5.5 <= lo <= -2.8):
            continue
        lonkm = 111.0 * math.cos(math.radians(la))
        reach = int(km / (lonkm * cell)) + 1 if lonkm > 1 else 400
        a, b = int(la // cell), int(lo // cell)
        near = any(j != i and ((coords[j][0] - la) * 111.0) ** 2 + ((coords[j][1] - lo) * lonkm) ** 2 <= km * km
                   for di in (-1, 0, 1) for dj in range(-reach, reach + 1) for j in coarse.get((a + di, b + dj), ()))
        out[i] = not near
    return out
