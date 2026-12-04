from datetime import date, datetime, timezone


def utc_today() -> date:
    """Fecha UTC (las particiones usan UTC; date.today() usaria la hora local del equipo)."""
    return datetime.now(timezone.utc).date()
