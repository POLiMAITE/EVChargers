"""Limpieza minima y explicita de filas estaticas antes de guardarlas (rigor cientifico: se cuenta lo que se descarta)."""

# Cajas geograficas generosas (lat_min, lat_max, lon_min, lon_max) para descartar coordenadas absurdas de la fuente
# (p. ej. puntos neerlandeses en EE. UU., (0,0) o (90,135)). Francia y Espana no se acotan: tienen territorios de ultramar.
BBOX = {"NL": (50.7, 53.7, 3.2, 7.3), "IE": (51.2, 55.5, -10.8, -5.3), "FI": (59.5, 70.2, 19.0, 32.0),
        "LT": (53.8, 56.5, 20.8, 26.9), "DE": (46.3, 55.2, 5.5, 17.2),  # DE incluye algun operador austriaco
         "CH": (45.7, 47.9, 5.9, 10.6)}


def coord_ok(country, lat, lon) -> bool:
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return False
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
