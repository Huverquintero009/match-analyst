from typing import Dict, Any, Tuple, Optional
import pandas as pd
from src.api.football_client import FootballClient
from src.models.poisson_model import (
    analizar_equipo_mejorado,
    analizar_h2h_mejorado,
    calcular_probabilidades_goles_mejorado,
    combinar_probabilidades_mejorado
)
from src.services.gemini_service import generar_analisis_inteligente_ia
from src.db.supabase_client import guardar_prediccion

def generar_recomendacion(probabilidades: dict) -> Tuple[dict, dict, str]:
    mercados = [
        {"mercado": "Más de 1.5 goles", "probabilidad": probabilidades["mas_15"], "tipo": "goles"},
        {"mercado": "Local o empate", "probabilidad": probabilidades["local_empate"], "tipo": "resultado"},
        {"mercado": "Visitante o empate", "probabilidad": probabilidades["visitante_empate"], "tipo": "resultado"},
        {"mercado": "Más de 2.5 goles", "probabilidad": probabilidades["mas_25"], "tipo": "goles"},
        {"mercado": "Ambos equipos marcan", "probabilidad": probabilidades["btts"], "tipo": "goles"}
    ]

    mercados_ordenados = sorted(mercados, key=lambda m: m["probabilidad"], reverse=True)
    principal = mercados_ordenados[0]
    alternativa = mercados_ordenados[1]

    probabilidad = principal["probabilidad"]
    if probabilidad >= 78:
        confianza = "Alta"
    elif probabilidad >= 68:
        confianza = "Media-alta"
    elif probabilidad >= 58:
        confianza = "Media"
    else:
        confianza = "Baja"

    return principal, alternativa, confianza

def generar_tendencias(
    nombre_local: str,
    nombre_visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    resumen_h2h: dict | None
) -> list:
    tendencias = []

    if resumen_local["porcentaje_marca"] >= 70:
        tendencias.append(f"{nombre_local} marcó en el {resumen_local['porcentaje_marca']}% de sus partidos recientes.")

    if resumen_visitante["porcentaje_marca"] >= 70:
        tendencias.append(f"{nombre_visitante} marcó en el {resumen_visitante['porcentaje_marca']}% de sus partidos recientes.")

    if resumen_local["porcentaje_recibe"] >= 70:
        tendencias.append(f"{nombre_local} recibió gol en el {resumen_local['porcentaje_recibe']}% de sus partidos recientes.")

    if resumen_visitante["porcentaje_recibe"] >= 70:
        tendencias.append(f"{nombre_visitante} recibió gol en el {resumen_visitante['porcentaje_recibe']}% de sus partidos recientes.")

    promedio_mas_15 = (resumen_local["porcentaje_mas_15"] + resumen_visitante["porcentaje_mas_15"]) / 2
    if promedio_mas_15 >= 70:
        tendencias.append("Los antecedentes recientes de ambos equipos favorecen un partido con al menos dos goles.")

    promedio_mas_25 = (resumen_local["porcentaje_mas_25"] + resumen_visitante["porcentaje_mas_25"]) / 2
    if promedio_mas_25 >= 65:
        tendencias.append("Ambos equipos presentan una tendencia reciente favorable a más de 2.5 goles.")

    promedio_btts = (resumen_local["porcentaje_btts"] + resumen_visitante["porcentaje_btts"]) / 2
    if promedio_btts >= 65:
        tendencias.append("La frecuencia reciente favorece que ambos equipos puedan marcar.")

    if resumen_h2h:
        if resumen_h2h["porcentaje_mas_15"] >= 70:
            tendencias.append("Los enfrentamientos directos también favorecen más de 1.5 goles.")
        if resumen_h2h["porcentaje_mas_25"] <= 35:
            tendencias.append("Los enfrentamientos directos han sido más cerrados que la forma reciente.")

    if not tendencias:
        tendencias.append("No se detecta una tendencia suficientemente dominante; los indicadores son mixtos.")

    return tendencias

class AnalystService:
    def __init__(self):
        self.client = FootballClient()

    def analizar_partido_completo(self, partido_metadata: dict, last_n: int = 10) -> dict:
        """
        Orquesta todo el flujo de análisis de un partido individual y lo guarda en base de datos.
        """
        fixture_id = int(partido_metadata["ID partido"])
        id_local = int(partido_metadata["ID local"])
        id_visitante = int(partido_metadata["ID visitante"])
        
        # 1. Consultar datos (Caché transparente integrada)
        datos_local, fuente_local = self.client.get_team_last_fixtures(id_local, last_n)
        datos_visitante, fuente_visitante = self.client.get_team_last_fixtures(id_visitante, last_n)
        datos_h2h, fuente_h2h = self.client.get_h2h_fixtures(id_local, id_visitante, last_n)

        # 2. Procesar estadísticas descriptivas avanzadas
        tabla_local, resumen_local = analizar_equipo_mejorado(datos_local, id_local)
        tabla_visitante, resumen_visitante = analizar_equipo_mejorado(datos_visitante, id_visitante)
        tabla_h2h, resumen_h2h = analizar_h2h_mejorado(datos_h2h, id_local, id_visitante)

        if resumen_local is None or resumen_visitante is None:
            raise ValueError("No hay suficientes partidos finalizados en el historial para generar un análisis.")

        # 3. Modelado Predictivo de Poisson
        probabilidades_poisson = calcular_probabilidades_goles_mejorado(resumen_local, resumen_visitante)
        
        # 4. Combinación de probabilidades con frecuencia empírica
        probabilidades = combinar_probabilidades_mejorado(
            probabilidades_poisson,
            resumen_local,
            resumen_visitante,
            resumen_h2h
        )

        # 5. Generar tendencias
        tendencias = generar_tendencias(
            partido_metadata["Local"],
            partido_metadata["Visitante"],
            resumen_local,
            resumen_visitante,
            resumen_h2h
        )

        # 6. Generar Recomendaciones
        principal, alternativa, confianza = generar_recomendacion(probabilidades)

        # 7. Generar Análisis por Inteligencia Artificial (Gemini) o Respaldo
        texto_analisis = generar_analisis_inteligente_ia(
            partido_metadata["Local"],
            partido_metadata["Visitante"],
            resumen_local,
            resumen_visitante,
            probabilidades,
            principal,
            confianza,
            tendencias,
            resumen_h2h
        )

        # Compilar resultado final de la vista
        resultado = {
            "id_partido": fixture_id,
            "partido": partido_metadata,
            "tabla_local": tabla_local,
            "tabla_visitante": tabla_visitante,
            "tabla_h2h": tabla_h2h,
            "resumen_local": resumen_local,
            "resumen_visitante": resumen_visitante,
            "resumen_h2h": resumen_h2h,
            "probabilidades": probabilidades,
            "tendencias": tendencias,
            "principal": principal,
            "alternativa": alternativa,
            "confianza": confianza,
            "texto_analisis": texto_analisis,
            "fuentes": {
                "local": fuente_local,
                "visitante": fuente_visitante,
                "h2h": fuente_h2h
            }
        }

        # 8. GUARDAR PREDICCIÓN EN BASE DE DATOS (PARA BACKTESTING)
        from src.config import ESTADOS_FINALIZADOS
        
        # Determinar estado de la predicción
        estado_fixture = partido_metadata.get("Estado", "NS")
        status_prediccion = "pending"
        goles_real_home = None
        goles_real_away = None
        outcome_real = None
        is_primary_correct = None
        is_secondary_correct = None

        if estado_fixture in ESTADOS_FINALIZADOS:
            status_prediccion = "finished"
            try:
                datos_partido_real = self.client.get_fixture_by_id(fixture_id)
                if datos_partido_real.get("response"):
                    f_detail = datos_partido_real["response"][0]
                    goles_real_home = f_detail.get("goals", {}).get("home")
                    goles_real_away = f_detail.get("goals", {}).get("away")
                    
                    if goles_real_home is not None and goles_real_away is not None:
                        if goles_real_home > goles_real_away:
                            outcome_real = "1"
                        elif goles_real_away > goles_real_home:
                            outcome_real = "2"
                        else:
                            outcome_real = "X"
                            
                        def evaluar_baja_nivel(mercado: str) -> bool:
                            m = mercado.lower()
                            g_tot = goles_real_home + goles_real_away
                            btts_v = goles_real_home > 0 and goles_real_away > 0
                            if "más de 1.5" in m: return g_tot >= 2
                            if "más de 2.5" in m: return g_tot >= 3
                            if "ambos" in m: return btts_v
                            if "local o empate" in m: return outcome_real in ["1", "X"]
                            if "visitante o empate" in m: return outcome_real in ["2", "X"]
                            if "gana local" in m: return outcome_real == "1"
                            if "gana visitante" in m: return outcome_real == "2"
                            return False
                        
                        is_primary_correct = evaluar_baja_nivel(principal["mercado"])
                        is_secondary_correct = evaluar_baja_nivel(alternativa["mercado"])
            except Exception:
                status_prediccion = "pending"

        pred_data = {
            "fixture_id": fixture_id,
            "match_date": partido_metadata.get("Fecha original"),
            "home_team": partido_metadata.get("Local"),
            "away_team": partido_metadata.get("Visitante"),
            "league_id": int(partido_metadata.get("ID liga")) if partido_metadata.get("ID liga") is not None else None,
            "league_name": partido_metadata.get("Liga"),
            "prob_home": float(probabilidades["local"]),
            "prob_draw": float(probabilidades["empate"]),
            "prob_away": float(probabilidades["visitante"]),
            "prob_over_15": float(probabilidades["mas_15"]),
            "prob_over_25": float(probabilidades["mas_25"]),
            "prob_btts": float(probabilidades["btts"]),
            "expected_score_home": float(probabilidades["goles_esperados_local"]),
            "expected_score_away": float(probabilidades["goles_esperados_visitante"]),
            "most_probable_score": probabilidades["marcador"],
            "recommendation_primary": principal["mercado"],
            "recommendation_secondary": alternativa["mercado"],
            "confidence": confianza,
            "status": status_prediccion,
            "actual_score_home": goles_real_home,
            "actual_score_away": goles_real_away,
            "actual_outcome": outcome_real,
            "is_primary_correct": is_primary_correct,
            "is_secondary_correct": is_secondary_correct
        }

        # Guardar en Supabase relacional
        guardar_prediccion(pred_data)

        return resultado
