from datetime import date, timedelta

import pandas as pd
import requests
import streamlit as st


st.set_page_config(
    page_title="Analizador de partidos",
    page_icon="⚽",
    layout="wide"
)

st.title("⚽ Analizador de partidos — Beta")
st.caption(
    "Consulta partidos de hoy, mañana o pasado mañana "
    "y selecciona uno para analizar."
)


# -----------------------------
# Cargar API Key de forma segura
# -----------------------------
try:
    API_KEY = st.secrets["API_FOOTBALL_KEY"]
except KeyError:
    st.error(
        "No se encontró la API Key. "
        "Debes agregarla en los secretos de Streamlit."
    )
    st.stop()


# -----------------------------
# Consulta de partidos con caché
# -----------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def consultar_partidos(fecha_consulta: str):
    url = "https://v3.football.api-sports.io/fixtures"

    headers = {
        "x-apisports-key": API_KEY
    }

    params = {
        "date": fecha_consulta
    }

    respuesta = requests.get(
        url,
        headers=headers,
        params=params,
        timeout=30
    )

    respuesta.raise_for_status()
    return respuesta.json()


# -----------------------------
# Selector limitado a 3 días
# -----------------------------
hoy = date.today()

opciones_fecha = {
    "Hoy": hoy,
    "Mañana": hoy + timedelta(days=1),
    "Pasado mañana": hoy + timedelta(days=2)
}

dia_seleccionado = st.radio(
    "Selecciona el día",
    options=list(opciones_fecha.keys()),
    horizontal=True
)

fecha_seleccionada = opciones_fecha[dia_seleccionado]

st.write(
    f"**Fecha seleccionada:** "
    f"{fecha_seleccionada.strftime('%d/%m/%Y')}"
)


if st.button(
    "Buscar partidos",
    type="primary",
    use_container_width=True
):
    try:
        with st.spinner("Consultando partidos..."):
            datos = consultar_partidos(
                fecha_seleccionada.isoformat()
            )

        if datos.get("errors"):
            st.error(
                f"La API devolvió este error: {datos['errors']}"
            )
            st.stop()

        registros = []

        for elemento in datos.get("response", []):
            registros.append({
                "ID partido": elemento["fixture"]["id"],
                "Fecha": elemento["fixture"]["date"],
                "País": elemento["league"]["country"],
                "Liga": elemento["league"]["name"],
                "Local": elemento["teams"]["home"]["name"],
                "Visitante": elemento["teams"]["away"]["name"],
                "Estado": elemento["fixture"]["status"]["short"],
                "ID local": elemento["teams"]["home"]["id"],
                "ID visitante": elemento["teams"]["away"]["id"]
            })

        tabla = pd.DataFrame(registros)

        if tabla.empty:
            st.warning(
                "No se encontraron partidos disponibles "
                "para esta fecha."
            )
        else:
            st.session_state["partidos"] = tabla
            st.session_state["fecha_busqueda"] = fecha_seleccionada

            st.success(
                f"Se encontraron {len(tabla)} partidos."
            )

    except requests.exceptions.Timeout:
        st.error(
            "La consulta tardó demasiado. "
            "Intenta nuevamente."
        )

    except requests.exceptions.RequestException as error:
        st.error(
            f"No fue posible consultar la API: {error}"
        )

    except Exception as error:
        st.error(
            f"Ocurrió un error inesperado: {error}"
        )


# -----------------------------
# Mostrar partidos encontrados
# -----------------------------
if "partidos" in st.session_state:
    tabla = st.session_state["partidos"].copy()

    st.divider()
    st.subheader("Partidos disponibles")

    columna_1, columna_2 = st.columns(2)

    with columna_1:
        paises = sorted(
            tabla["País"].dropna().unique().tolist()
        )

        pais = st.selectbox(
            "Filtrar por país",
            options=["Todos"] + paises
        )

    tabla_filtrada = tabla.copy()

    if pais != "Todos":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["País"] == pais
        ]

    with columna_2:
        ligas = sorted(
            tabla_filtrada["Liga"]
            .dropna()
            .unique()
            .tolist()
        )

        liga = st.selectbox(
            "Filtrar por liga",
            options=["Todas"] + ligas
        )

    if liga != "Todas":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["Liga"] == liga
        ]

    busqueda = st.text_input(
        "Buscar un equipo",
        placeholder="Ejemplo: Nacional, Benfica, Flamengo..."
    )

    if busqueda:
        filtro_equipo = (
            tabla_filtrada["Local"]
            .str.contains(busqueda, case=False, na=False)
            |
            tabla_filtrada["Visitante"]
            .str.contains(busqueda, case=False, na=False)
        )

        tabla_filtrada = tabla_filtrada[filtro_equipo]

    if tabla_filtrada.empty:
        st.warning(
            "No hay partidos con los filtros seleccionados."
        )

    else:
        st.dataframe(
            tabla_filtrada[
                [
                    "País",
                    "Liga",
                    "Local",
                    "Visitante",
                    "Estado"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )

        tabla_filtrada = tabla_filtrada.reset_index(drop=True)

        opciones = []

        for indice, fila in tabla_filtrada.iterrows():
            opciones.append(
                f"{indice} | {fila['Liga']} | "
                f"{fila['Local']} vs {fila['Visitante']}"
            )

        seleccion = st.selectbox(
            "Selecciona el partido que deseas analizar",
            options=opciones
        )

        indice_seleccionado = int(
            seleccion.split("|")[0].strip()
        )

        partido = tabla_filtrada.iloc[indice_seleccionado]

        st.divider()
        st.subheader("Partido seleccionado")

        local, centro, visitante = st.columns([4, 1, 4])

        with local:
            st.metric(
                "Equipo local",
                partido["Local"]
            )

        with centro:
            st.markdown("## VS")

        with visitante:
            st.metric(
                "Equipo visitante",
                partido["Visitante"]
            )

        st.write(f"**Liga:** {partido['Liga']}")
        st.write(f"**País:** {partido['País']}")
        st.write(f"**Estado:** {partido['Estado']}")

        if st.button(
            "Analizar partido",
            use_container_width=True
        ):
            st.session_state["partido_seleccionado"] = (
                partido.to_dict()
            )

            st.success(
                "Partido seleccionado correctamente."
            )

            st.info(
                "En el siguiente paso activaremos aquí "
                "los últimos partidos, enfrentamientos directos, "
                "tendencias, probabilidades y recomendación."
            )
