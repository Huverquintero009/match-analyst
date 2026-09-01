import streamlit as st


def match_card(local: str, visitante: str, prob_local: float, prob_visitante: float, estado: str = "Próximo"):
    """
    Card compacta para mostrar un partido con probabilidades de predicción.

    estado: "Próximo", "En vivo", "Finalizado"
    """
    badge_class = {
        "En vivo": "badge-live",
        "Finalizado": "badge-lose",
        "Próximo": "badge-win",
    }.get(estado, "badge-win")

    with st.container(border=True):
        col_estado, _ = st.columns([1, 3])
        with col_estado:
            st.markdown(f'<span class="badge {badge_class}">{estado}</span>', unsafe_allow_html=True)

        col1, col2, col3 = st.columns([2, 1, 2])
        with col1:
            st.markdown(f"**{local}**")
            st.progress(prob_local, text=f"{prob_local*100:.0f}%")
        with col2:
            st.markdown("<h3 style='text-align:center; margin-top:0;'>VS</h3>", unsafe_allow_html=True)
        with col3:
            st.markdown(f"**{visitante}**")
            st.progress(prob_visitante, text=f"{prob_visitante*100:.0f}%")
