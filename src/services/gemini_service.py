import os
from typing import Optional
from src.config import CREDENTIALS

IA_ACTIVA = False

try:
    api_key = CREDENTIALS.get("GEMINI_API_KEY")
    if api_key:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        IA_ACTIVA = True
except Exception:
    IA_ACTIVA = False

def generar_analisis_inteligente_ia(
    nombre_local: str,
    nombre_visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    probabilidades: dict,
    recomendacion: dict,
    confianza: str,
    tendencias: list,
    resumen_h2h: dict = None
) -> str:
    """
    Usa Google Gemini para generar un reporte anal?tico experto y contextualizado del partido.
    Si la IA no est? configurada o falla, genera un an?lisis por regla/plantilla de respaldo.
    """
    if not IA_ACTIVA:
        return generar_analisis_respaldo(
            nombre_local, nombre_visitante, resumen_local, resumen_visitante, 
            probabilidades, recomendacion, resumen_h2h
        )
        
    try:
        import google.generativeai as genai
        model = genai.GenerativeModel('gemini-1.5-flash')
        
        tendencias_str = "\n".join([f"- {t}" for t in tendencias])
        
        # Construcci?n del prompt rico en datos
        prompt = f"""
        Act?a como un analista t?ctico de f?tbol profesional y cient?fico de datos deportivos de nivel ?lite.
        Analiza el siguiente partido con base en los datos provistos y genera un reporte experto de 3 p?rrafos en espa?ol.
        
        PARTIDO: {nombre_local} vs {nombre_visitante}
        
        ESTAD?STICAS RECIENTES (?ltimos 10 partidos):
        - {nombre_local} (Local):
          Forma: {resumen_local.get('forma')}
          Rendimiento: {resumen_local.get('victorias')}V - {resumen_local.get('empates')}E - {resumen_local.get('derrotas')}P
          Puntos prom. por partido: {resumen_local.get('puntos_promedio')}
          Goles anotados p/partido: {resumen_local.get('promedio_favor')} (Simple: {resumen_local.get('promedio_favor_simple')})
          Goles recibidos p/partido: {resumen_local.get('promedio_contra')} (Simple: {resumen_local.get('promedio_contra_simple')})
          Porcentaje Ambos Marcan (BTTS): {resumen_local.get('porcentaje_btts')}%
          Porcentaje M?s 2.5 goles: {resumen_local.get('porcentaje_mas_25')}%
          
        - {nombre_visitante} (Visitante):
          Forma: {resumen_visitante.get('forma')}
          Rendimiento: {resumen_visitante.get('victorias')}V - {resumen_visitante.get('empates')}E - {resumen_visitante.get('derrotas')}P
          Puntos prom. por partido: {resumen_visitante.get('puntos_promedio')}
          Goles anotados p/partido: {resumen_visitante.get('promedio_favor')} (Simple: {resumen_visitante.get('promedio_favor_simple')})
          Goles recibidos p/partido: {resumen_visitante.get('promedio_contra')} (Simple: {resumen_visitante.get('promedio_contra_simple')})
          Porcentaje Ambos Marcan (BTTS): {resumen_visitante.get('porcentaje_btts')}%
          Porcentaje M?s 2.5 goles: {resumen_visitante.get('porcentaje_mas_25')}%
        """
        
        if resumen_h2h:
            prompt += f"""
            ENFRENTAMIENTOS DIRECTOS (H2H - ?ltimos {resumen_h2h.get('partidos')} partidos):
            - Victorias {nombre_local}: {resumen_h2h.get('victorias_local')}
            - Empates: {resumen_h2h.get('empates')}
            - Victorias {nombre_visitante}: {resumen_h2h.get('victorias_visitante')}
            - Promedio de goles por partido H2H: {resumen_h2h.get('promedio_goles')}
            - Porcentaje BTTS H2H: {resumen_h2h.get('porcentaje_btts')}%
            - Porcentaje Over 2.5 H2H: {resumen_h2h.get('porcentaje_mas_25')}%
            """
            
        prompt += f"""
        ESTIMACIONES DEL MODELO MATEM?TICO (Poisson Avanzado):
        - Probabilidad Gana {nombre_local}: {probabilidades.get('local')}%
        - Probabilidad Empate: {probabilidades.get('empate')}%
        - Probabilidad Gana {nombre_visitante}: {probabilidades.get('visitante')}%
        - Probabilidad Ambos Marcan (BTTS): {probabilidades.get('btts')}%
        - Probabilidad M?s de 1.5 goles: {probabilidades.get('mas_15')}%
        - Probabilidad M?s de 2.5 goles: {probabilidades.get('mas_25')}%
        - Goles esperados: {nombre_local} {probabilidades.get('goles_esperados_local')} vs {probabilidades.get('goles_esperados_visitante')} {nombre_visitante}
        - Marcador estad?stico m?s probable: {probabilidades.get('marcador')}
        
        RECOMENDACI?N DEL SISTEMA:
        - Mercado sugerido: {recomendacion.get('mercado')} ({recomendacion.get('probabilidad')}% probabilidad)
        - Nivel de confianza: {confianza}
        
        TENDENCIAS CLAVE DETECTADAS:
        {tendencias_str}
        
        INSTRUCCIONES PARA EL REPORTE:
        1. Primer p?rrafo (An?lisis de Forma): Compara la inercia competitiva (momentum) de ambos equipos, ponderando su ofensiva y defensiva reciente. Menciona si hay un desequilibrio notable entre ataque/defensa.
        2. Segundo p?rrafo (Contexto Matem?tico e Hist?rico): Justifica las probabilidades de Poisson analizando si coinciden o contrastan con el historial de H2H directo. Interpreta el volumen de goles estimado (Over/Under/BTTS).
        3. Tercer p?rrafo (Conclusi?n T?ctica y Recomendaci?n): Resume el escenario t?ctico esperado (ej. partido cerrado, contraataques r?pidos, dominio absoluto de un bando) y valida anal?ticamente la recomendaci?n de '{recomendacion.get('mercado')}' bajo la confianza '{confianza}'.
        
        Escribe de manera fluida, anal?tica, profesional y sin usar vi?etas ni formatear con subt?tulos. Usa un tono que inspire confianza y rigor t?cnico.
        """
        
        respuesta = model.generate_content(prompt)
        return respuesta.text.strip()
        
    except Exception as e:
        return f"*(An?lisis de respaldo por falla de API de IA)*\n\n" + generar_analisis_respaldo(
            nombre_local, nombre_visitante, resumen_local, resumen_visitante, 
            probabilidades, recomendacion, resumen_h2h
        )

def generar_analisis_respaldo(
    nombre_local: str,
    nombre_visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    probabilidades: dict,
    recomendacion: dict,
    resumen_h2h: dict = None
) -> str:
    """
    Genera un texto de an?lisis determinista cl?sico (retrocompatible).
    """
    if resumen_local["puntos_promedio"] > resumen_visitante["puntos_promedio"] + 0.4:
        forma = f"{nombre_local} llega con mejor forma reciente que {nombre_visitante}."
    elif resumen_visitante["puntos_promedio"] > resumen_local["puntos_promedio"] + 0.4:
        forma = f"{nombre_visitante} presenta una forma reciente superior a {nombre_local}."
    else:
        forma = "Los equipos llegan con un rendimiento reciente relativamente equilibrado."

    goles = (
        f"El modelo estima {probabilidades['goles_esperados_local']} goles para {nombre_local} "
        f"y {probabilidades['goles_esperados_visitante']} para {nombre_visitante}."
    )

    historial = ""
    if resumen_h2h:
        historial = (
            f" En los {resumen_h2h['partidos']} enfrentamientos directos analizados, "
            f"el promedio de goles fue de {resumen_h2h['promedio_goles']} por partido."
        )

    conclusion = (
        f" El mercado con mayor respaldo estad?stico es **{recomendacion['mercado']}**, "
        f"con una estimaci?n del {recomendacion['probabilidad']}%."
    )

    return f"{forma} {goles}{historial}{conclusion}"
