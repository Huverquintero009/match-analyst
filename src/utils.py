from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from src.config import ZONA_COLOMBIA


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def hoy_colombia():
    return datetime.now(ZONA_COLOMBIA).date()


def convertir_fecha_supabase(fecha_texto: str) -> datetime:
    return datetime.fromisoformat(fecha_texto.replace("Z", "+00:00"))


def formatear_fecha_partido(fecha_texto: str) -> str:
    """
    Formatea una fecha ISO a la zona horaria de Colombia (dd/mm/YYYY hh:mm AM/PM).
    Si falla el parseo, devuelve el texto original o un valor por defecto.
    """
    if not fecha_texto:
        return "Sin fecha"

    try:
        fecha = datetime.fromisoformat(fecha_texto.replace("Z", "+00:00"))
        fecha_colombia = fecha.astimezone(ZONA_COLOMBIA)
        return fecha_colombia.strftime("%d/%m/%Y %I:%M %p")
    except Exception:
        return fecha_texto or "Sin fecha"
