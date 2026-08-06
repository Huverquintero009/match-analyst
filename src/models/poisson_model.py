import math
from typing import Dict, Any, Tuple, List, Optional
import pandas as pd

def calcular_pesos_recencia(n_partidos: int, alfa: float = 0.08) -> List[float]:
    """
    Genera pesos de decaimiento exponencial para dar m?s peso a los partidos recientes.
    """
    return [math.exp(-alfa * i) for i in range(n_partidos)]

def calcular_promedio_ponderado(
    df: pd.DataFrame, 
    columna_goles: str, 
    columna_condicion: str = None, 
    condicion_valor: str = None,
    alfa: float = 0.08
) -> float:
    """
    Calcula el promedio de goles ponderado por recencia, opcionalmente filtrando por condici?n (Local/Visitante).
    """
    df_filtrado = df.copy()
    if columna_condicion and condicion_valor:
        df_filtrado = df_filtrado[df_filtrado[columna_condicion] == condicion_valor]
        
    if df_filtrado.empty:
        # Si no hay partidos en esa condici?n, usamos el dataset general
        df_filtrado = df.copy()
        
    n = len(df_filtrado)
    if n == 0:
        return 0.0
        
    pesos = calcular_pesos_recencia(n, alfa)
    
    goles = df_filtrado[columna_goles].tolist()
    sum_productos = sum(g * p for g, p in zip(goles, pesos))
    sum_pesos = sum(pesos[:n])
    
    return round(sum_productos / sum_pesos, 2)

def analizar_equipo_mejorado(datos_api: dict, id_equipo: int, alfa: float = 0.08) -> Tuple[pd.DataFrame, Optional[dict]]:
    """
    Procesa los ?ltimos partidos de un equipo calculando estad?sticas avanzadas con ponderaci?n de recencia y condici?n.
    """
    from src.config import ESTADOS_FINALIZADOS
    from src.utils import formatear_fecha_partido
    
    registros = []

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        estado = fixture.get("status", {}).get("short")

        if estado not in ESTADOS_FINALIZADOS:
            continue

        equipos = elemento.get("teams", {})
        goles = elemento.get("goals", {})

        goles_local = goles.get("home")
        goles_visitante = goles.get("away")

        if goles_local is None or goles_visitante is None:
            continue

        id_local = equipos.get("home", {}).get("id")
        es_local = id_local == id_equipo

        if es_local:
            goles_favor = goles_local
            goles_contra = goles_visitante
            condicion = "Local"
        else:
            goles_favor = goles_visitante
            goles_contra = goles_local
            condicion = "Visitante"

        if goles_favor > goles_contra:
            resultado = "G"
            icono = "??"
        elif goles_favor == goles_contra:
            resultado = "E"
            icono = "??"
        else:
            resultado = "P"
            icono = "??"

        goles_totales = goles_local + goles_visitante

        registros.append({
            "Fecha": formatear_fecha_partido(fixture.get("date")).split(" ")[0] if fixture.get("date") else "N/D",
            "Liga": elemento.get("league", {}).get("name") or "Desconocida",
            "Local": equipos.get("home", {}).get("name") or "Desconocido",
            "Marcador": f"{goles_local} - {goles_visitante}",
            "Visitante": equipos.get("away", {}).get("name") or "Desconocido",
            "Condici?n": condicion,
            "Resultado": resultado,
            "Forma": icono,
            "Goles favor": goles_favor,
            "Goles contra": goles_contra,
            "Goles totales": goles_totales,
            "M?s 1.5": int(goles_totales >= 2),
            "M?s 2.5": int(goles_totales >= 3),
            "Ambos marcan": int(goles_local > 0 and goles_visitante > 0),
            "Marc?": int(goles_favor > 0),
            "Recibi?": int(goles_contra > 0)
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    partidos = len(tabla)
    
    # C?lculos ponderados por recencia
    prom_favor_gral = calcular_promedio_ponderado(tabla, "Goles favor", alfa=alfa)
    prom_favor_cond = calcular_promedio_ponderado(tabla, "Goles favor", "Condici?n", "Local", alfa=alfa)
    
    prom_contra_gral = calcular_promedio_ponderado(tabla, "Goles contra", alfa=alfa)
    prom_contra_cond = calcular_promedio_ponderado(tabla, "Goles contra", "Condici?n", "Local", alfa=alfa)
    
    # Mezcla equilibrada: 40% general, 60% espec?fico de condici?n (siendo local o visitante actualmente)
    promedio_favor_final = round((prom_favor_gral * 0.40) + (prom_favor_cond * 0.60), 2)
    promedio_contra_final = round((prom_contra_gral * 0.40) + (prom_contra_cond * 0.60), 2)

    resumen = {
        "partidos": partidos,
        "victorias": int((tabla["Resultado"] == "G").sum()),
        "empates": int((tabla["Resultado"] == "E").sum()),
        "derrotas": int((tabla["Resultado"] == "P").sum()),
        "puntos_promedio": round(((tabla["Resultado"] == "G").sum() * 3 + (tabla["Resultado"] == "E").sum()) / partidos, 2),
        "goles_favor_total": int(tabla["Goles favor"].sum()),
        "goles_contra_total": int(tabla["Goles contra"].sum()),
        "promedio_favor": promedio_favor_final,
        "promedio_contra": promedio_contra_final,
        "promedio_favor_simple": round(tabla["Goles favor"].mean(), 2),
        "promedio_contra_simple": round(tabla["Goles contra"].mean(), 2),
        "promedio_total": round(tabla["Goles totales"].mean(), 2),
        "porcentaje_mas_15": round(tabla["M?s 1.5"].mean() * 100, 1),
        "porcentaje_mas_25": round(tabla["M?s 2.5"].mean() * 100, 1),
        "porcentaje_btts": round(tabla["Ambos marcan"].mean() * 100, 1),
        "porcentaje_marca": round(tabla["Marc?"].mean() * 100, 1),
        "porcentaje_recibe": round(tabla["Recibi?"].mean() * 100, 1),
        "forma": " ".join(tabla["Forma"].tolist())
    }

    return tabla, resumen

def analizar_h2h_mejorado(datos_api: dict, id_local_actual: int, id_visitante_actual: int) -> Tuple[pd.DataFrame, Optional[dict]]:
    """
    Analiza enfrentamientos directos entre ambos equipos de manera robusta.
    """
    from src.config import ESTADOS_FINALIZADOS
    from src.utils import formatear_fecha_partido
    
    registros = []

    victorias_local_actual = 0
    victorias_visitante_actual = 0
    empates = 0

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        estado = fixture.get("status", {}).get("short")

        if estado not in ESTADOS_FINALIZADOS:
            continue

        equipos = elemento.get("teams", {})
        goles = elemento.get("goals", {})

        goles_local = goles.get("home")
        goles_visitante = goles.get("away")

        if goles_local is None or goles_visitante is None:
            continue

        equipo_local_id = equipos.get("home", {}).get("id")
        equipo_visitante_id = equipos.get("away", {}).get("id")
        goles_totales = goles_local + goles_visitante

        ganador_id = None
        if goles_local > goles_visitante:
            ganador_id = equipo_local_id
        elif goles_visitante > goles_local:
            ganador_id = equipo_visitante_id

        if ganador_id == id_local_actual:
            victorias_local_actual += 1
        elif ganador_id == id_visitante_actual:
            victorias_visitante_actual += 1
        else:
            empates += 1

        registros.append({
            "Fecha": formatear_fecha_partido(fixture.get("date")).split(" ")[0] if fixture.get("date") else "N/D",
            "Local": equipos.get("home", {}).get("name") or "Desconocido",
            "Marcador": f"{goles_local} - {goles_visitante}",
            "Visitante": equipos.get("away", {}).get("name") or "Desconocido",
            "M?s 1.5": int(goles_totales >= 2),
            "M?s 2.5": int(goles_totales >= 3),
            "Ambos marcan": int(goles_local > 0 and goles_visitante > 0),
            "Goles totales": goles_totales
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    resumen = {
        "partidos": len(tabla),
        "victorias_local": victorias_local_actual,
        "empates": empates,
        "victorias_visitante": victorias_visitante_actual,
        "promedio_goles": round(tabla["Goles totales"].mean(), 2),
        "porcentaje_mas_15": round(tabla["M?s 1.5"].mean() * 100, 1),
        "porcentaje_mas_25": round(tabla["M?s 2.5"].mean() * 100, 1),
        "porcentaje_btts": round(tabla["Ambos marcan"].mean() * 100, 1)
    }

    return tabla, resumen

def probabilidad_poisson(goles_esperados: float, cantidad_goles: int) -> float:
    if goles_esperados <= 0:
        return 1.0 if cantidad_goles == 0 else 0.0
    return (math.exp(-goles_esperados) * (goles_esperados ** cantidad_goles)) / math.factorial(cantidad_goles)

def calcular_probabilidades_goles_mejorado(resumen_local: dict, resumen_visitante: dict) -> dict:
    """
    Aplica la distribuci?n de Poisson utilizando los promedios de goles avanzados.
    """
    ataque_local = (resumen_local["promedio_favor"] + resumen_visitante["promedio_contra"]) / 2
    ataque_visitante = (resumen_visitante["promedio_favor"] + resumen_local["promedio_contra"]) / 2

    ataque_local = max(0.1, min(ataque_local, 4.0))
    ataque_visitante = max(0.1, min(ataque_visitante, 4.0))

    matriz = {}
    for goles_local in range(0, 7):
        for goles_visitante in range(0, 7):
            prob = (
                probabilidad_poisson(ataque_local, goles_local) * 
                probabilidad_poisson(ataque_visitante, goles_visitante)
            )
            matriz[(goles_local, goles_visitante)] = prob

    prob_local = sum(p for (gl, gv), p in matriz.items() if gl > gv)
    prob_empate = sum(p for (gl, gv), p in matriz.items() if gl == gv)
    prob_visitante = sum(p for (gl, gv), p in matriz.items() if gv > gl)

    prob_mas_15 = sum(p for (gl, gv), p in matriz.items() if gl + gv >= 2)
    prob_mas_25 = sum(p for (gl, gv), p in matriz.items() if gl + gv >= 3)
    prob_btts = sum(p for (gl, gv), p in matriz.items() if gl > 0 and gv > 0)

    marcador_probable = max(matriz, key=matriz.get)

    return {
        "goles_esperados_local": round(ataque_local, 2),
        "goles_esperados_visitante": round(ataque_visitante, 2),
        "local": round(prob_local * 100, 1),
        "empate": round(prob_empate * 100, 1),
        "visitante": round(prob_visitante * 100, 1),
        "local_empate": round((prob_local + prob_empate) * 100, 1),
        "visitante_empate": round((prob_visitante + prob_empate) * 100, 1),
        "mas_15": round(prob_mas_15 * 100, 1),
        "mas_25": round(prob_mas_25 * 100, 1),
        "btts": round(prob_btts * 100, 1),
        "marcador": f"{marcador_probable[0]} - {marcador_probable[1]}",
        "matriz_completa": matriz
    }

def combinar_probabilidades_mejorado(
    probabilidades_poisson: dict,
    resumen_local: dict,
    resumen_visitante: dict,
    resumen_h2h: dict | None
) -> dict:
    """
    Combina las estimaciones de Poisson con el peso hist?rico directo (emp?rico).
    """
    h2h_mas_15 = resumen_h2h["porcentaje_mas_15"] if resumen_h2h else 50
    h2h_mas_25 = resumen_h2h["porcentaje_mas_25"] if resumen_h2h else 50
    h2h_btts = resumen_h2h["porcentaje_btts"] if resumen_h2h else 50

    mas_15 = (
        probabilidades_poisson["mas_15"] * 0.45 +
        resumen_local["porcentaje_mas_15"] * 0.20 +
        resumen_visitante["porcentaje_mas_15"] * 0.20 +
        h2h_mas_15 * 0.15
    )

    mas_25 = (
        probabilidades_poisson["mas_25"] * 0.45 +
        resumen_local["porcentaje_mas_25"] * 0.20 +
        resumen_visitante["porcentaje_mas_25"] * 0.20 +
        h2h_mas_25 * 0.15
    )

    btts = (
        probabilidades_poisson["btts"] * 0.45 +
        resumen_local["porcentaje_btts"] * 0.20 +
        resumen_visitante["porcentaje_btts"] * 0.20 +
        h2h_btts * 0.15
    )

    return {
        **probabilidades_poisson,
        "mas_15": round(mas_15, 1),
        "mas_25": round(mas_25, 1),
        "btts": round(btts, 1)
    }
