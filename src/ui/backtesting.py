import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.db.supabase_client import comprobar_supabase, obtener_metricas_backtesting
from src.services.sync_service import sincronizar_resultados_pendientes


def _columna_resumen_confianza(por_confianza: dict) -> pd.DataFrame:
    filas = []

    for confianza, datos in por_confianza.items():
        total = datos["total"]
        aciertos = datos["aciertos"]

        filas.append({
            "Confianza": confianza,
            "Total": total,
            "Aciertos": aciertos,
            "Precisi?n %": round(
                (aciertos / total) * 100, 1
            ) if total > 0 else 0.0
        })

    return pd.DataFrame(filas)


def _columna_resumen_liga(por_liga: dict) -> pd.DataFrame:
    filas = []

    for liga, datos in por_liga.items():
        total = datos["total"]
        aciertos = datos["aciertos"]

        filas.append({
            "Liga": liga,
            "Total": total,
            "Aciertos": aciertos,
            "Precisi?n %": round(
                (aciertos / total) * 100, 1
            ) if total > 0 else 0.0
        })

    return pd.DataFrame(filas)


def render():
    st.header("?? Backtesting de Predicciones")
    st.caption(
        "Eval?a la precisi?n hist?rica del modelo midiendo qu? tan "
        "acertadas fueron las recomendaciones guardadas."
    )

    if not comprobar_supabase():
        st.error(
            "No se pudo conectar con Supabase. Esta secci?n requiere "
            "de la base de datos para consultar el historial."
        )
        return

    col_sync, _ = st.columns([1, 3])

    with col_sync:
        if st.button(
            "Re-sincronizar resultados",
            use_container_width=True
        ):
            with st.spinner("Sincronizando predicciones pendientes..."):
                resumen = sincronizar_resultados_pendientes()

            st.success(
                f"Sincronizaci?n completada: "
                f"{resumen['sincronizadas']} actualizadas de "
                f"{resumen['evaluadas']} evaluadas."
            )

    metricas = obtener_metricas_backtesting()

    if not metricas:
        st.info(
            "A?n no hay predicciones finalizadas en la base de datos. "
            "Genera an?lisis desde la p?gina ? Analizador de Partido."
        )
        return

    total = metricas["total_analizados"]

    st.divider()
    st.subheader("KPIs generales")

    c1, c2, c3 = st.columns(3)

    c1.metric("Predicciones analizadas", total)
    c2.metric(
        "Acierto recomendaci?n principal",
        f"{metricas['porcentaje_primaria']}%"
    )
    c3.metric(
        "Acierto recomendaci?n secundaria",
        f"{metricas['porcentaje_secundaria']}%"
    )

    st.divider()
    st.subheader("Precisi?n por nivel de confianza")

    if metricas.get("por_confianza"):
        df_confianza = _columna_resumen_confianza(
            metricas["por_confianza"]
        )

        col_graf, col_tabla = st.columns(2)

        with col_graf:
            fig = go.Figure(
                go.Bar(
                    x=df_confianza["Confianza"],
                    y=df_confianza["Precisi?n %"],
                    marker_color="#1f77b4",
                    text=df_confianza["Precisi?n %"],
                    textposition="outside"
                )
            )

            fig.update_layout(
                yaxis_title="Precisi?n %",
                height=340,
                margin=dict(l=40, r=20, t=40, b=40),
                yaxis=dict(range=[0, 105])
            )

            st.plotly_chart(fig, use_container_width=True)

        with col_tabla:
            st.dataframe(
                df_confianza,
                use_container_width=True,
                hide_index=True
            )
    else:
        st.caption("Sin datos por nivel de confianza.")

    st.divider()
    st.subheader("Precisi?n por liga")

    if metricas.get("por_liga"):
        df_liga = _columna_resumen_liga(metricas["por_liga"])

        col_graf, col_tabla = st.columns(2)

        with col_graf:
            fig_liga = go.Figure(
                go.Bar(
                    x=df_liga["Liga"],
                    y=df_liga["Precisi?n %"],
                    marker_color="#ff7f0e",
                    text=df_liga["Precisi?n %"],
                    textposition="outside"
                )
            )

            fig_liga.update_layout(
                yaxis_title="Precisi?n %",
                height=360,
                margin=dict(l=40, r=20, t=40, b=80),
                yaxis=dict(range=[0, 105]),
                xaxis_tickangle=-30
            )

            st.plotly_chart(fig_liga, use_container_width=True)

        with col_tabla:
            st.dataframe(
                df_liga,
                use_container_width=True,
                hide_index=True
            )
    else:
        st.caption("Sin datos por liga.")

    st.divider()
    st.subheader("Historial de predicciones")

    predicciones = metricas.get("raw_predictions", [])

    if predicciones:
        df_historial = pd.DataFrame(predicciones)

        columnas = [
            "home_team",
            "away_team",
            "league_name",
            "recommendation_primary",
            "confidence",
            "actual_outcome",
            "is_primary_correct"
        ]

        columnas = [c for c in columnas if c in df_historial.columns]

        if "is_primary_correct" in df_historial.columns:
            df_historial["Resultado"] = df_historial[
                "is_primary_correct"
            ].map(
                {True: "? Acierto", False: "? Fallo", None: "? Pendiente"}
            )

            columnas.append("Resultado")

        df_historial["Partido"] = (
            df_historial["home_team"] + " vs " + df_historial["away_team"]
        )

        st.dataframe(
            df_historial[
                ["Partido", "league_name", "recommendation_primary",
                 "confidence", "actual_outcome", "Resultado"]
            ].sort_index(ascending=False),
            use_container_width=True,
            hide_index=True
        )
    else:
        st.caption("No hay predicciones en el historial.")
