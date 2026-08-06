import os
from datetime import datetime, timedelta, timezone
from supabase import Client, create_client
import streamlit as st
from src.config import CREDENTIALS, ZONA_COLOMBIA

# Inicializaci?n de Supabase
supabase: Client = None

try:
    url = CREDENTIALS.get('SUPABASE_URL')
    key = CREDENTIALS.get('SUPABASE_SECRET_KEY')
    if url and key:
        supabase = create_client(url, key)
except Exception as error:
    pass

def comprobar_supabase() -> bool:
    """
    Comprueba si la conexi?n a Supabase y la tabla api_cache est?n disponibles.
    """
    if not supabase:
        return False
    try:
        supabase.table('api_cache').select('id').limit(1).execute()
        return True
    except Exception:
        return False

# =========================================================
# L?GICA DE CACH? DE API
# =========================================================

def convertir_fecha_supabase(fecha_texto: str) -> datetime:
    return datetime.fromisoformat(fecha_texto.replace('Z', '+00:00'))

def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)

def leer_cache(cache_key: str):
    if not supabase:
        return None
    try:
        resultado = (
            supabase
            .table('api_cache')
            .select('response_data, expires_at')
            .eq('cache_key', cache_key)
            .limit(1)
            .execute()
        )
        if not resultado.data:
            return None
            
        registro = resultado.data[0]
        vencimiento = convertir_fecha_supabase(registro['expires_at'])
        
        if vencimiento <= ahora_utc():
            return None
            
        return registro['response_data']
    except Exception:
        return None

def guardar_cache(
    cache_key: str,
    endpoint: str,
    parametros: dict,
    datos: dict,
    horas_vigencia: int
) -> bool:
    if not supabase:
        return False
        
    creado = ahora_utc()
    vence = creado + timedelta(hours=horas_vigencia)
    
    registro = {
        'cache_key': cache_key,
        'endpoint': endpoint,
        'parameters': parametros,
        'response_data': datos,
        'created_at': creado.isoformat(),
        'expires_at': vence.isoformat()
    }
    
    try:
        existente = (
            supabase
            .table('api_cache')
            .select('id')
            .eq('cache_key', cache_key)
            .limit(1)
            .execute()
        )
        
        if existente.data:
            supabase.table('api_cache').update(registro).eq('cache_key', cache_key).execute()
        else:
            supabase.table('api_cache').insert(registro).execute()
        return True
    except Exception:
        return False

# =========================================================
# L?GICA DE MODELADO RELACIONAL (PREDICCIONES Y BACKTESTING)
# =========================================================

def guardar_prediccion(pred_data: dict) -> bool:
    """
    Guarda o actualiza una predicci?n de partido en la tabla 'predictions'.
    """
    if not supabase:
        return False
    try:
        existente = (
            supabase
            .table('predictions')
            .select('fixture_id')
            .eq('fixture_id', pred_data['fixture_id'])
            .limit(1)
            .execute()
        )
        
        if existente.data:
            supabase.table('predictions').update(pred_data).eq('fixture_id', pred_data['fixture_id']).execute()
        else:
            supabase.table('predictions').insert(pred_data).execute()
        return True
    except Exception as e:
        print(f'Error al guardar prediccion: {e}')
        return False

def obtener_predicciones_pendientes() -> list:
    """
    Obtiene las predicciones cuyo estado es 'pending' y el partido ya deber?a haber terminado.
    """
    if not supabase:
        return []
    try:
        hace_dos_media_horas = (ahora_utc() - timedelta(hours=2.5)).isoformat()
        
        resultado = (
            supabase
            .table('predictions')
            .select('*')
            .eq('status', 'pending')
            .lt('match_date', hace_dos_media_horas)
            .execute()
        )
        return resultado.data
    except Exception:
        return []

def actualizar_resultado_prediccion(
    fixture_id: int, 
    goles_home: int, 
    goles_away: int, 
    status: str = 'finished'
) -> bool:
    """
    Actualiza una predicci?n con los resultados reales del partido y calcula si fue un acierto.
    """
    if not supabase:
        return False
    try:
        pred = (
            supabase
            .table('predictions')
            .select('*')
            .eq('fixture_id', fixture_id)
            .limit(1)
            .execute()
        )
        
        if not pred.data:
            return False
            
        prediccion = pred.data[0]
        
        resultado_real = 'X'
        if goles_home > goles_away:
            resultado_real = '1'
        elif goles_away > goles_home:
            resultado_real = '2'
            
        goles_totales = goles_home + goles_away
        btts_real = goles_home > 0 and goles_away > 0
        
        def evaluar_recomendacion(mercado: str) -> bool:
            if not mercado:
                return False
            m = mercado.lower()
            if 'm?s de 1.5' in m or 'over 1.5' in m:
                return goles_totales >= 2
            if 'm?s de 2.5' in m or 'over 2.5' in m:
                return goles_totales >= 3
            if 'ambos equipos marcan' in m or 'btts' in m:
                return btts_real
            if 'local o empate' in m or '1x' in m:
                return resultado_real in ['1', 'X']
            if 'visitante o empate' in m or 'x2' in m:
                return resultado_real in ['2', 'X']
            if 'gana local' in m or 'local' in m:
                return resultado_real == '1'
            if 'gana visitante' in m or 'visitante' in m:
                return resultado_real == '2'
            return False

        is_primary_correct = evaluar_recomendacion(prediccion.get('recommendation_primary'))
        is_secondary_correct = evaluar_recomendacion(prediccion.get('recommendation_secondary'))
        
        datos_actualizados = {
            'status': status,
            'actual_score_home': goles_home,
            'actual_score_away': goles_away,
            'actual_outcome': resultado_real,
            'is_primary_correct': is_primary_correct,
            'is_secondary_correct': is_secondary_correct
        }
        
        supabase.table('predictions').update(datos_actualizados).eq('fixture_id', fixture_id).execute()
        return True
    except Exception as e:
        print(f'Error al actualizar resultado: {e}')
        return False

def obtener_metricas_backtesting() -> dict:
    """
    Retorna m?tricas consolidadas sobre el rendimiento hist?rico de las predicciones guardadas.
    """
    if not supabase:
        return {}
    try:
        resultado = (
            supabase
            .table('predictions')
            .select('*')
            .eq('status', 'finished')
            .execute()
        )
        
        predicciones = resultado.data
        if not predicciones:
            return {}
            
        total = len(predicciones)
        aciertos_primaria = sum(1 for p in predicciones if p.get('is_primary_correct') is True)
        aciertos_secundaria = sum(1 for p in predicciones if p.get('is_secondary_correct') is True)
        
        por_confianza = {}
        for p in predicciones:
            conf = p.get('confidence', 'Desconocida')
            if conf not in por_confianza:
                por_confianza[conf] = {'total': 0, 'aciertos': 0}
            por_confianza[conf]['total'] += 1
            if p.get('is_primary_correct') is True:
                por_confianza[conf]['aciertos'] += 1
                
        por_liga = {}
        for p in predicciones:
            liga = p.get('league_name', 'Otra')
            if liga not in por_liga:
                por_liga[liga] = {'total': 0, 'aciertos': 0}
            por_liga[liga]['total'] += 1
            if p.get('is_primary_correct') is True:
                por_liga[liga]['aciertos'] += 1
                
        return {
            'total_analizados': total,
            'aciertos_primaria': aciertos_primaria,
            'porcentaje_primaria': round((aciertos_primaria / total) * 100, 1) if total > 0 else 0,
            'aciertos_secundaria': aciertos_secundaria,
            'porcentaje_secundaria': round((aciertos_secundaria / total) * 100, 1) if total > 0 else 0,
            'por_confianza': por_confianza,
            'por_liga': por_liga,
            'raw_predictions': predicciones
        }
    except Exception as e:
        print(f'Error en metricas: {e}')
        return {}
