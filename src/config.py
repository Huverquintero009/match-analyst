import os
from datetime import timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import streamlit as st

# Zona horaria estándar para el análisis (con fallback a UTC en Windows sin tzdata)
try:
    ZONA_COLOMBIA = ZoneInfo('America/Bogota')
except ZoneInfoNotFoundError:
    try:
        import tzdata  # noqa: F401
        ZONA_COLOMBIA = ZoneInfo('America/Bogota')
    except Exception:
        ZONA_COLOMBIA = timezone.utc

# URLs base de servicios
BASE_URL_FOOTBALL = 'https://v3.football.api-sports.io'

# Estados de partidos considerados finalizados
ESTADOS_FINALIZADOS = {'FT', 'AET', 'PEN'}


def obtener_secretos():
    config = {}

    # 1. API-Football Key
    if 'API_FOOTBALL_KEY' in st.secrets:
        config['API_FOOTBALL_KEY'] = st.secrets['API_FOOTBALL_KEY']
    else:
        config['API_FOOTBALL_KEY'] = os.getenv('API_FOOTBALL_KEY')

    # 2. Supabase URL
    if 'SUPABASE_URL' in st.secrets:
        config['SUPABASE_URL'] = st.secrets['SUPABASE_URL']
    else:
        config['SUPABASE_URL'] = os.getenv('SUPABASE_URL')

    # 3. Supabase Secret Key
    if 'SUPABASE_SECRET_KEY' in st.secrets:
        config['SUPABASE_SECRET_KEY'] = st.secrets['SUPABASE_SECRET_KEY']
    else:
        config['SUPABASE_SECRET_KEY'] = os.getenv('SUPABASE_SECRET_KEY')

    # 4. Gemini API Key (Opcional, desactivará la IA si no está)
    if 'GEMINI_API_KEY' in st.secrets:
        config['GEMINI_API_KEY'] = st.secrets['GEMINI_API_KEY']
    else:
        config['GEMINI_API_KEY'] = os.getenv('GEMINI_API_KEY')

    # Validaciones críticas
    faltantes = []
    for clave in ['API_FOOTBALL_KEY', 'SUPABASE_URL', 'SUPABASE_SECRET_KEY']:
        if not config.get(clave):
            faltantes.append(clave)

    if faltantes:
        detalle = ', '.join(faltantes)
        raise KeyError(
            "Faltan las siguientes credenciales en st.secrets "
            f"o variables de entorno: {detalle}"
        )

    return config


# Inicializar configuración global
try:
    CREDENTIALS = obtener_secretos()
except Exception as e:
    CREDENTIALS = {}
    # Se capturará en los componentes para no detener la inicialización si no hay interfaz activa
