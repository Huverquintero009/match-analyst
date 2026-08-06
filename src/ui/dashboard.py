from datetime import timedelta

import pandas as pd
import streamlit as st

from src.api.football_client import FootballClient
from src.db.supabase_client import comprobar_supabase
from src.utils import hoy_colombia
from src.ui.helpers import construir_tabla_partidos


def render():
    st.header("?? Dashboard de Partidos")
    st.caption(
        "Consulta los partidos del d?a, filtra por liga o pa?s y "
        "gu?rdalos para analizarlos."
    )

    if not comprobar_supabase():
        st.warning(
            "No se pudo conectar con Supabase. Los resultados no "
            "se guardar?n en cach? ni en el historial de predicciones."
        )

    # -----------------------------------------------------
    # Selector de fecha
    # -----------------------------------------------------
    hoy = hoy_colombia()

    opciones_fecha = {
        "Hoy": hoy,
        "Ma?ana": hoy + timedelta(days=1),
        "Pasado ma?ana": hoy + timedelta(days=2)
    }

    dia_seleccionado = st.radio(
        "Selecciona el d?a",
        options=list(opciones_fecha.keys()),
        horizontal=True
    )

    fecha_seleccionada = opciones_fecha[dia_seleccionado]

    st.write(
        f"**Fecha seleccionada:** {fecha_seleccionada.strftime('%d/%m/%Y')}"
    )

    if st.button(
        "Buscar partidos",
        type="primary",
        use_container_width=True
    ):
        try:
            client = FootballClient()

            with st.spinner("Consultando partidos..."):
                datos, fuente = client.get_fixtures_by_date(
                    fecha_seleccionada.isoformat()
                )

            tabla = construir_tabla_partidos(datos)

            if tabla.empty:
                st.warning("No se encontraron partidos para la fecha.")
                st.session_state.pop("partidos", None)
                st.session_state.pop("fuente_partidos", None)
            else:
                st.session_state["partidos"] = tabla
                st.session_state["fuente_partidos"] = fuente

                st.success(
                    f"Se encontraron {len(tabla)} partidos."
                )
                st.caption(f"Fuente: {fuente}")

        except Exception as error:
            st.error("No fue posible consultar los partidos.")
            st.exception(error)

    # -----------------------------------------------------
    # Mostrar partidos guardados
    # -----------------------------------------------------
    if "partidos" not in st.session_state:
        st.info(
            "Presiona **Buscar partidos** para cargar los encuentros "
            "disponibles de la fecha seleccionada."
        )
        return

    tabla = st.session_state["partidos"].copy()

    if tabla.empty:
        st.info("No hay partidos cargados.")
        return

    st.divider()
    st.subheader("Partidos disponibles")

    st.caption(
        "Datos cargados desde: "
        f"{st.session_state.get('fuente_partidos', 'N/D')}"
    )

    # M?tricas resumen
    col_m1, col_m2, col_m3 = st.columns(3)

    col_m1.metric("Total partidos", len(tabla))
    col_m2.metric("Ligas", tabla["Liga"].nunique())
    col_m3.metric("Pa?ses", tabla["Pa?s"].nunique())

    # Filtros
    columna_pais, columna_liga = st.columns(2)

    with columna_pais:
        paises = sorted(tabla["Pa?s"].dropna().unique().tolist())
        pais = st.selectbox("Filtrar por pa?s", ["Todos"] + paises)

    tabla_filtrada = tabla.copy()

    if pais != "Todos":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["Pa?s"] == pais
        ]

    with columna_liga:
        ligas = sorted(tabla_filtrada["Liga"].dropna().unique().tolist())
        liga = st.selectbox("Filtrar por liga", ["Todas"] + ligas)

    if liga != "Todas":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["Liga"] == liga
        ]

    busqueda = st.text_input(
        "Buscar un equipo",
        placeholder="Ejemplo: Nacional, Santa Fe..."
    )

    if busqueda:
        filtro = (
            tabla_filtrada["Local"].str.contains(
                busqueda, case=False, na=False
            )
            | tabla_filtrada["Visitante"].str.contains(
                busqueda, case=False, na=False
            )
        )
        tabla_filtrada = tabla_filtrada[filtro]

    if tabla_filtrada.empty:
        st.warning("No hay partidos con esos filtros.")
        return

    st.dataframe(
        tabla_filtrada[
            ["Fecha", "Pa?s", "Liga", "Local", "Visitante", "Estado"]
        ],
        use_container_width=True,
        hide_index=True
    )

    # Preparar opciones para el analizador
    tabla_filtrada = tabla_filtrada.reset_index(drop=True)

    opciones = []
    for indice, fila in tabla_filtrada.iterrows():
        opciones.append(
            f"{indice} | {fila['Liga']} | "
            f"{fila['Local']} vs {fila['Visitante']}"
        )

    st.session_state["opciones_partidos"] = opciones
    st.session_state["tabla_filtrada"] = tabla_filtrada

    st.caption(
        "Ve a la p?gina **? Analizador de Partido** para seleccionar "
        "y analizar uno de estos encuentros."
    )
