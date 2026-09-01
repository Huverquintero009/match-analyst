from typing import Optional

from src.api.football_client import FootballClient
from src.config import ESTADOS_FINALIZADOS
from src.db.supabase_client import (
    actualizar_resultado_prediccion,
    obtener_predicciones_pendientes
)


def sincronizar_resultados_pendientes(
    client: Optional[FootballClient] = None
) -> dict:
    """
    Sincroniza las predicciones pendientes cuyo partido ya debería haber terminado.
    - Lee las predicciones 'pending' cuyo match_date es anterior a hace 2.5 horas.
    - Consulta el fixture real en API-Football.
    - Si está finalizado, actualiza la predicción con el resultado real y calcula aciertos.
    Devuelve un dict con el resumen de la sincronización.
    """
    if client is None:
        client = FootballClient()

    pendientes = obtener_predicciones_pendientes()

    sincronizadas = 0
    errores = 0
    sin_resultado = 0

    for prediccion in pendientes:
        fixture_id = prediccion.get("fixture_id")

        if fixture_id is None:
            continue

        try:
            datos = client.get_fixture_by_id(fixture_id, force_fresh=True)

            response = datos.get("response") or []
            if not response:
                continue

            fixture = response[0]
            estado = (
                fixture.get("fixture", {})
                .get("status", {})
                .get("short")
            )

            if estado not in ESTADOS_FINALIZADOS:
                sin_resultado += 1
                continue

            goles = fixture.get("goals", {})
            goles_home = goles.get("home")
            goles_away = goles.get("away")

            if goles_home is None or goles_away is None:
                sin_resultado += 1
                continue

            ok = actualizar_resultado_prediccion(
                fixture_id=fixture_id,
                goles_home=goles_home,
                goles_away=goles_away,
                status="finished"
            )

            if ok:
                sincronizadas += 1
            else:
                errores += 1

        except Exception:
            errores += 1

    return {
        "evaluadas": len(pendientes),
        "sincronizadas": sincronizadas,
        "errores": errores,
        "pendientes_restantes": len(pendientes) - sincronizadas - errores
    }
