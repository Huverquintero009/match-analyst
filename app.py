import streamlit as st

from src.config import CREDENTIALS
from src.db.supabase_client import comprobar_supabase
from src.services.gemini_service import IA_ACTIVA
from src.services.sync_service import sincronizar_resultados_pendientes
from src.ui import backtesting, dashboard, leagues, match_analyzer

st.set_page_config(
    page_title="Match Analyst",
    page_icon="?",
    layout="wide"
)

st.title("? Match Analyst")
st.caption(
    "Partidos, estad?sticas, tendencias y recomendaciones basadas en datos."
)

# -----------------------------------------------------
# Sidebar: estado y navegaci?n
# -----------------------------------------------------
with st.sidebar:
    st.subheader("Estado del sistema")

    if CREDENTIALS:
        st.success("? Credenciales cargadas")
    else:
        st.error(
            "? Faltan credenciales. Config?ralas en st.secrets "
            "o variables de entorno."
        )

    if comprobar_supabase():
        st.success("? Base de datos conectada")
    else:
        st.warning("?? Supabase no disponible")

    if IA_ACTIVA:
        st.success("?? IA anal?tica: **Gemini activa**")
    else:
        st.info("?? IA anal?tica: respaldo cl?sico (sin Gemini)")

    st.divider()

    pagina = st.radio(
        "Navegaci?n",
        options=[
            "?? Dashboard",
            "? Analizador de Partido",
            "?? Anal?tica de Ligas",
            "?? Backtesting"
        ],
        label_visibility="collapsed"
    )

# -----------------------------------------------------
# Sincronizaci?n autom?tica de predicciones (una vez por sesi?n)
# -----------------------------------------------------
if "sync_ejecutado" not in st.session_state:
    if comprobar_supabase():
        with st.spinner("Sincronizando resultados de predicciones..."):
            resumen = sincronizar_resultados_pendientes()

        if resumen["sincronizadas"] > 0:
            st.caption(
                f"?? Se actualizaron {resumen['sincronizadas']} "
                "predicciones con resultados reales."
            )

    st.session_state["sync_ejecutado"] = True

# -----------------------------------------------------
# Router de p?ginas
# -----------------------------------------------------
if pagina == "?? Dashboard":
    dashboard.render()
elif pagina == "? Analizador de Partido":
    match_analyzer.render()
elif pagina == "?? Anal?tica de Ligas":
    leagues.render()
elif pagina == "?? Backtesting":
    backtesting.render()
