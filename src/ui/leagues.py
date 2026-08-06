from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.api.football_client import FootballClient
from src.config import ESTADOS_FINALIZADOS
from src.utils import hoy_colombia


LIGAS_POPULARES = [
    {"nombre": "Premier League", "id": 39},
    {"nombre": "La Liga", "id": 140},
    {"nombre": "Serie A", "id": 135},
    {"nombre": "Bundesliga", "id": 78},
    {"nombre": "Ligue 1", "id": 61},
    {"nombre": "Eredivisie", "id": 88},
    {"nombre": "Brasileir?o Serie A", "id": 71},
    {"nombre": "Liga BetPlay (Colombia)", "id": 239},
    {"nombre": "Primera Divisi?n (Argentina)", "id": 128},
    {"nombre": "MLS", "id": 253}
]


def _procesar_partidos_liga(datos_api: dict) -> pd.DataFrame:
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

        goles_totales = goles_local + goles_visitante

        registros.append({
            "Fecha": fixture.get("date"),
            "Local": equipos.get("home", {}).get("name"),
            "Visitante": equipos.get("away", {}).get("name"),
            "Goles local": goles_local,
            "Goles visitante": goles_visitante,
            "Goles totales": goles_totales,
            "M?s 2.5": int(goles_totales >= 3),
            "BTTS": int(goles_local > 0 and goles_visitante > 0),
            "Gana local": int(goles_local > goles_visitante),
            "Empate": int(goles_local == goles_visitante),
            "Gana visitante": int(goles_visitante > goles_local)
        })

    return pd.DataFrame(registros)


def render():
    st.header("?? Anal?tica de Ligas")
    st.caption(
        "Estad?sticas agregadas de las principales ligas del mundo "
        "para detectar patrones y contexto del campeonato."
    )

    nombre_liga = st.selectbox(
        "Selecciona la liga",
        options=[liga["nombre"] for liga in LIGAS_POPULARES]
    )

    liga = next(
        l for l in LIGAS_POPULARES if l["nombre"] == nombre_liga
    )

    anio = hoy_colombia().year
    temporada = st.selectbox(
        "Temporada",
        options=[anio, anio - 1]
    )

    if st.button("Analizar liga", type="primary", use_container_width=True):
        try:
            client = FootballClient()

            with st.spinner("Consultando partidos de la liga..."):
                datos, fuente = client.get_league_fixtures(
                    liga["id"],
                    temporada
                )

            tabla = _procesar_partidos_liga(datos)

            if tabla.empty:
                st.warning(
                    "No se encontraron partidos finalizados de esta liga "
                    "para la temporada seleccionada."
                )
                return

            st.session_state["analisis_liga"] = tabla
            st.session_state["liga_seleccionada"] = nombre_liga

            st.success(
                f"Se analizaron {len(tabla)} partidos finalizados."
            )
            st.caption(f"Fuente: {fuente}")

        except Exception as error:
            st.error("No fue posible consultar la liga.")
            st.exception(error)

    if "analisis_liga" not in st.session_state:
        st.info("Selecciona una liga y presiona **Analizar liga**.")
        return

    tabla = st.session_state["analisis_liga"]
    nombre_liga = st.session_state["liga_seleccionada"]

    st.divider()
    st.subheader(f"Resumen de {nombre_liga}")

    partidos = len(tabla)
    goles_totales = int(tabla["Goles totales"].sum())

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Partidos", partidos)
    c2.metric("Goles totales", goles_totales)
    c3.metric(
        "Promedio goles/partido",
        round(tabla["Goles totales"].mean(), 2)
    )
    c4.metric(
        "BTTS %",
        f"{round(tabla['BTTS'].mean() * 100, 1)}%"
    )

    c5, c6, c7 = st.columns(3)

    c5.metric(
        "Gana local %",
        f"{round(tabla['Gana local'].mean() * 100, 1)}%"
    )
    c6.metric(
        "Empate %",
        f"{round(tabla['Empate'].mean() * 100, 1)}%"
    )
    c7.metric(
        "Gana visitante %",
        f"{round(tabla['Gana visitante'].mean() * 100, 1)}%"
    )

    col_graf_1, col_graf_2 = st.columns(2)

    with col_graf_1:
        fig_resultados = go.Figure(
            go.Bar(
                x=["Local", "Empate", "Visitante"],
                y=[
                    round(tabla["Gana local"].mean() * 100, 1),
                    round(tabla["Empate"].mean() * 100, 1),
                    round(tabla["Gana visitante"].mean() * 100, 1)
                ],
                marker_color=["#2e7d32", "#f9a825", "#c62828"],
                text=[
                    f"{round(tabla['Gana local'].mean() * 100, 1)}%",
                    f"{round(tabla['Empate'].mean() * 100, 1)}%",
                    f"{round(tabla['Gana visitante'].mean() * 100, 1)}%"
                ],
                textposition="outside"
            )
        )

        fig_resultados.update_layout(
            title="Distribuci?n de resultados",
            yaxis_title="Porcentaje",
            height=320,
            margin=dict(l=40, r=20, t=60, b=40)
        )

        st.plotly_chart(fig_resultados, use_container_width=True)

    with col_graf_2:
        fig_goles = go.Figure(
            go.Histogram(
                x=tabla["Goles totales"],
                nbinsx=9,
                marker_color="#1565c0"
            )
        )

        fig_goles.update_layout(
            title="Distribuci?n de goles por partido",
            xaxis_title="Goles totales",
            yaxis_title="Partidos",
            height=320,
            margin=dict(l=40, r=20, t=60, b=40)
        )

        st.plotly_chart(fig_goles, use_container_width=True)

    st.divider()

    tabla_resumen = tabla.copy()
    tabla_resumen["Fecha"] = pd.to_datetime(
        tabla_resumen["Fecha"],
        utc=True,
        errors="coerce"
    ).dt.strftime("%d/%m/%Y")

    st.dataframe(
        tabla_resumen[
            [
                "Fecha",
                "Local",
                "Visitante",
                "Goles local",
                "Goles visitante",
                "Goles totales"
            ]
        ].sort_values("Fecha", ascending=False),
        use_container_width=True,
        hide_index=True
    )
