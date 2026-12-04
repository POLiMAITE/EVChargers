"""Limpieza minima y explicita de filas estaticas antes de guardarlas (rigor cientifico: se cuenta lo que se descarta)."""

MAX_POWER_KW = 1500.0  # por encima suele ser un error de unidades (W guardados como kW); MCS camiones ~3.75 MW es excepcional


def clean_static(rows: list[dict]):
    """Devuelve (filas_limpias, n_duplicados_eliminados, n_valores_invalidos).
    - evse_id duplicado: se conserva la primera aparicion.
    - max_power_kw fuera de (0, 1500] -> None (no se adivina la unidad).
    - lat/lon fuera de rango geografico -> None."""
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
        if lat is not None and not (-90 <= lat <= 90) or lon is not None and not (-180 <= lon <= 180):
            r["lat"] = r["lon"] = None
            bad += 1
        out.append(r)
    return out, dups, bad
