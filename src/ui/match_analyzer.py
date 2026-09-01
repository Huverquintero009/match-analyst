import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.services.analyst_service import AnalystService
from src.ui.helpers import mostrar_equipo
from src.ui.components import match_card


def _grafico_mapa_calor(matriz: dict):
    """
    Genera un mapa de calor 7x7 de la matriz de probabilidades de marcadores.
    """
    etiquetas = ["0", "1", "2", "3", "4", "5", "6"]

    valores = [[0.0] * 7 for _ in range(7)]

    for (g_local, g_visitante), prob in matriz.items():
        if g_local <= 6 and g_visitante <= 6:
            valores[g_visitante][g_local] = prob * 100

    figura = go.Figure(
        data=go.Heatmap(
            z=valores,
            x=etiquetas,
            y=etiquetas,
            colorscale="RdYlGn",
            zmin=0,
            zmax=max(15.0, max(max(fila) for fila in valores)),
            hovertemplate=(
                "Local %{x} - %{y} Visitante<br>"
                "Probabilidad: %{z:.2f}%<extra></extra>"
            )
        )
    )

    figura.update_layout(
        title="Probabilidad de marcadores (%)",
        xaxis_title=f"Goles {st.session_state.get('_local_nombre', 'Local')}",
        yaxis_title=f"Goles {st.session_state.get('_visit_nombre', 'Visitante')}",
        height=420,
        margin=dict(l=40, r=20, t=60, b=40)
    )

    return figura


def _grafico_goles_esperados(probabilidades: dict, nombre_local: str, nombre_visitante: str):
    figura = go.Figure(
        go.Bar(
            x=[nombre_local, nombre_visitante],
            y=[
                probabilidades["goles_esperados_local"],
                probabilidades["goles_esperados_visitante"]
            ],
            marker_color=["#2e7d32", "#c62828"],
            text=[
                f'{probabilidades["goles_esperados_local"]}',
                f'{probabilidades["goles_esperados_visitante"]}'
            ],
            textposition="outside"
        )
    )

    figura.update_layout(
        title="Goles esperados (xG)",
        yaxis_title="Goles",
        height=320,
        margin=dict(l=40, r=20, t=60, b=40)
    )

    return figura


def render():
    st.header("⚽ Analizador de Partido")
    st.caption(
        "Selecciona un partido cargado desde el Dashboard y ejecuta "
        "el análisis predictivo completo."
    )

    if "partidos" not in st.session_state:
        st.info(
            "Primero carga los partidos desde la página **📊 Dashboard**."
        )
        return

    opciones = st.session_state.get("opciones_partidos", [])
    tabla = st.session_state.get("tabla_filtrada")

    if not opciones or tabla is None or tabla.empty:
        st.info("No hay partidos disponibles. Vuelve al Dashboard.")
        return

    seleccion = st.selectbox("Selecciona el partido", opciones)

    indice = int(seleccion.split("|")[0].strip())
    partido = tabla.iloc[indice]

    st.divider()
    st.subheader("Partido seleccionado")

    local, centro, visitante = st.columns([4, 1, 4])

    with local:
        if partido.get("Logo local"):
            st.image(partido["Logo local"], width=80)
        st.metric("Equipo local", partido["Local"])

    with centro:
        st.markdown("## VS")

    with visitante:
        if partido.get("Logo visitante"):
            st.image(partido["Logo visitante"], width=80)
        st.metric("Equipo visitante", partido["Visitante"])

    st.write(f"**Fecha:** {partido['Fecha']}")
    st.write(f"**Liga:** {partido['Liga']}")
    st.write(f"**País:** {partido['País']}")
    st.write(f"**Estado:** {partido['Estado']}")

    if st.button(
        "Analizar partido",
        type="primary",
        use_container_width=True
    ):
        try:
            progreso = st.progress(0)
            estado = st.empty()

            estado.write("Iniciando análisis...")
            progreso.progress(10)

            service = AnalystService()

            estado.write("Consultando historial y generando modelo...")
            progreso.progress(40)

            analisis = service.analizar_partido_completo(partido.to_dict())

            estado.write("Preparando visualización...")
            progreso.progress(85)

            st.session_state["analisis"] = analisis

            progreso.progress(100)
            estado.success("Análisis completado.")
        except ValueError as error:
            st.error(str(error))
        except Exception as error:
            st.error("Ocurrió un error generando el análisis.")
            st.exception(error)

    if "analisis" not in st.session_state:
        return

    analisis = st.session_state["analisis"]
    partido = analisis["partido"]

    st.divider()
    st.header("📊 Análisis del partido")

    fuentes = analisis["fuentes"]

    st.caption(
        "Fuentes: "
        f"local — {fuentes['local']} | "
        f"visitante — {fuentes['visitante']} | "
        f"H2H — {fuentes['h2h']}"
    )

    # Tabs de equipos
    pestana_local, pestana_visitante, pestana_h2h = st.tabs(
        [
            partido["Local"],
            partido["Visitante"],
            "Enfrentamientos directos"
        ]
    )

    with pestana_local:
        mostrar_equipo(
            partido["Local"],
            analisis["tabla_local"],
            analisis["resumen_local"]
        )

    with pestana_visitante:
        mostrar_equipo(
            partido["Visitante"],
            analisis["tabla_visitante"],
            analisis["resumen_visitante"]
        )

    with pestana_h2h:
        resumen_h2h = analisis["resumen_h2h"]

        if resumen_h2h is None:
            st.warning("No hay enfrentamientos directos disponibles.")
        else:
            c1, c2, c3 = st.columns(3)

            c1.metric(f"Victorias {partido['Local']}", resumen_h2h["victorias_local"])
            c2.metric("Empates", resumen_h2h["empates"])
            c3.metric(f"Victorias {partido['Visitante']}", resumen_h2h["victorias_visitante"])

            columnas = ["Fecha", "Local", "Marcador", "Visitante"]
            columnas = [c for c in columnas if c in analisis["tabla_h2h"].columns]

            st.dataframe(
                analisis["tabla_h2h"][columnas],
                use_container_width=True,
                hide_index=True
            )

    st.divider()
    st.subheader("📈 Probabilidades estimadas")

    probabilidades = analisis["probabilidades"]

    estado_map = {"FT": "Finalizado", "NS": "Próximo", "1H": "En vivo", "2H": "En vivo", "HT": "En vivo"}
    estado_partido = estado_map.get(partido.get("Estado", "NS"), "Próximo")

    match_card(
        local=partido["Local"],
        visitante=partido["Visitante"],
        prob_local=probabilidades["local"] / 100,
        prob_visitante=probabilidades["visitante"] / 100,
        estado=estado_partido,
    )

    c4, c5, c6 = st.columns(3)
    c4.metric("Más de 1.5 goles", f"{probabilidades['mas_15']}%")
    c5.metric("Más de 2.5 goles", f"{probabilidades['mas_25']}%")
    c6.metric("Ambos marcan", f"{probabilidades['btts']}%")

    st.write(
        f"**Marcador estadístico más probable:** "
        f"{probabilidades['marcador']}"
    )
    st.write(
        f"**Goles esperados:** {partido['Local']} "
        f"{probabilidades['goles_esperados_local']} — "
        f"{probabilidades['goles_esperados_visitante']} "
        f"{partido['Visitante']}"
    )

    # Guardar nombres para los gráficos
    st.session_state["_local_nombre"] = partido["Local"]
    st.session_state["_visit_nombre"] = partido["Visitante"]

    col_grafico_1, col_grafico_2 = st.columns(2)

    with col_grafico_1:
        matriz = probabilidades.get("matriz_completa")
        if matriz:
            st.plotly_chart(
                _grafico_mapa_calor(matriz),
                use_container_width=True
            )
        else:
            st.caption("Matriz de marcadores no disponible.")

    with col_grafico_2:
        st.plotly_chart(
            _grafico_goles_esperados(
                probabilidades,
                partido["Local"],
                partido["Visitante"]
            ),
            use_container_width=True
        )

    st.divider()
    st.subheader("🔥 Tendencias detectadas")

    for tendencia in analisis["tendencias"]:
        st.write(f"• {tendencia}")

    st.divider()
    st.subheader("🤖 Análisis inteligente")

    st.info(analisis["texto_analisis"])

    principal = analisis["principal"]
    alternativa = analisis["alternativa"]

    st.subheader("🎯 Recomendación principal")

    st.success(
        f"**{principal['mercado']}**\n\n"
        f"Probabilidad estimada: **{principal['probabilidad']}%**\n\n"
        f"Confianza: **{analisis['confianza']}**"
    )

    st.subheader("Alternativa")

    st.write(
        f"**{alternativa['mercado']}** — "
        f"{alternativa['probabilidad']}%"
    )

    st.warning(
        "Las probabilidades son estimaciones estadísticas. "
        "No garantizan el resultado del partido ni convierten "
        "una selección en una apuesta segura."
    )
