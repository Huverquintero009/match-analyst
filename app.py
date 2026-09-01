import streamlit as st
from pathlib import Path

from src.config import CREDENTIALS
from src.db.supabase_client import comprobar_supabase
from src.services.gemini_service import IA_ACTIVA
from src.services.sync_service import sincronizar_resultados_pendientes
from src.ui import backtesting, dashboard, leagues, match_analyzer

st.set_page_config(
    page_title="Match Analyst",
    page_icon="⚽",
    layout="wide"
)

_css_path = Path(__file__).parent / "src" / "ui" / "assets" / "style.css"
if _css_path.exists():
    st.markdown(f"<style>{_css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

st.title("⚽ Match Analyst")
st.caption(
    "Partidos, estadísticas, tendencias y recomendaciones basadas en datos."
)

# -----------------------------------------------------
# Sidebar: estado y navegación
# -----------------------------------------------------
with st.sidebar:
    st.subheader("Estado del sistema")

    if CREDENTIALS:
        st.success("✅ Credenciales cargadas")
    else:
        st.error(
            "❌ Faltan credenciales. Configúralas en st.secrets "
            "o variables de entorno."
        )

    if comprobar_supabase():
        st.success("✅ Base de datos conectada")
    else:
        st.warning("⚠️ Supabase no disponible")

    if IA_ACTIVA:
        st.success("🤖 IA analítica: **Gemini activa**")
    else:
        st.info("🤖 IA analítica: respaldo clásico (sin Gemini)")

    st.divider()

    pagina = st.radio(
        "Navegación",
        options=[
            "📊 Dashboard",
            "⚽ Analizador de Partido",
            "🏆 Analítica de Ligas",
            "📈 Backtesting"
        ],
        label_visibility="collapsed"
    )

# -----------------------------------------------------
# Sincronización automática de predicciones (una vez por sesión)
# -----------------------------------------------------
if "sync_ejecutado" not in st.session_state:
    if comprobar_supabase():
        with st.spinner("Sincronizando resultados de predicciones..."):
            resumen = sincronizar_resultados_pendientes()

        if resumen["sincronizadas"] > 0:
            st.caption(
                f"🔄 Se actualizaron {resumen['sincronizadas']} "
                "predicciones con resultados reales."
            )

    st.session_state["sync_ejecutado"] = True

# -----------------------------------------------------
# Router de páginas
# -----------------------------------------------------
if pagina == "📊 Dashboard":
    dashboard.render()
elif pagina == "⚽ Analizador de Partido":
    match_analyzer.render()
elif pagina == "🏆 Analítica de Ligas":
    leagues.render()
elif pagina == "📈 Backtesting":
    backtesting.render()
