import pandas as pd
import streamlit as st

from src.utils import formatear_fecha_partido
from src.ui.components.charts import racha_chart


def construir_tabla_partidos(datos_api: dict) -> pd.DataFrame:
    """
    Construye un DataFrame plano con los partidos de la respuesta de API-Football.
    Incluye la columna 'ID liga' para persistencia relacional.
    """
    registros = []

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        liga = elemento.get("league", {})
        equipos = elemento.get("teams", {})

        local = equipos.get("home", {})
        visitante = equipos.get("away", {})

        registros.append({
            "ID partido": fixture.get("id"),
            "Fecha original": fixture.get("date"),
            "Fecha": formatear_fecha_partido(fixture.get("date")),
            "País": liga.get("country"),
            "Liga": liga.get("name"),
            "ID liga": liga.get("id"),
            "Local": local.get("name"),
            "Visitante": visitante.get("name"),
            "Estado": fixture.get("status", {}).get("short"),
            "ID local": local.get("id"),
            "ID visitante": visitante.get("id"),
            "Logo local": local.get("logo"),
            "Logo visitante": visitante.get("logo")
        })

    return pd.DataFrame(registros)


def mostrar_equipo(nombre: str, tabla: pd.DataFrame, resumen: dict):
    """
    Renderiza el panel de un equipo con sus métricas y su historial reciente.
    """
    st.markdown(f"### {nombre}")

    if resumen is None:
        st.warning("No hay suficientes partidos finalizados.")
        return

    st.markdown(f"**Forma reciente:** {resumen['forma']}")

    if not tabla.empty and "Resultado" in tabla.columns:
        puntos_map = {"G": 3, "E": 1, "P": 0}
        puntos = tabla["Resultado"].map(puntos_map).tolist()[::-1]
        fechas = tabla["Fecha"].tolist()[::-1]
        st.plotly_chart(
            racha_chart(fechas, puntos, nombre="Puntos por partido"),
            use_container_width=True,
        )

    columna_1, columna_2, columna_3 = st.columns(3)

    columna_1.metric("Victorias", resumen["victorias"])
    columna_2.metric("Empates", resumen["empates"])
    columna_3.metric("Derrotas", resumen["derrotas"])

    columna_4, columna_5, columna_6 = st.columns(3)

    columna_4.metric("Goles a favor / partido", resumen["promedio_favor"])
    columna_5.metric("Goles recibidos / partido", resumen["promedio_contra"])
    columna_6.metric("Goles totales / partido", resumen["promedio_total"])

    columnas_tabla = [
        "Fecha",
        "Liga",
        "Local",
        "Marcador",
        "Visitante",
        "Condición",
        "Resultado"
    ]

    columnas_disponibles = [c for c in columnas_tabla if c in tabla.columns]

    st.dataframe(
        tabla[columnas_disponibles],
        use_container_width=True,
        hide_index=True
    )
