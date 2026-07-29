from datetime import date, datetime, timedelta, timezone

import pandas as pd
import requests
import streamlit as st
from supabase import Client, create_client


# =========================================================
# CONFIGURACIÓN GENERAL
# =========================================================

st.set_page_config(
    page_title="Match Analyst",
    page_icon="⚽",
    layout="wide"
)

st.title("⚽ Match Analyst — Beta")
st.caption(
    "Consulta partidos de hoy, mañana o pasado mañana "
    "y selecciona el encuentro que deseas analizar."
)


# =========================================================
# CREDENCIALES PRIVADAS
# =========================================================

try:
    API_FOOTBALL_KEY = st.secrets["API_FOOTBALL_KEY"]
    SUPABASE_URL = st.secrets["SUPABASE_URL"]
    SUPABASE_SECRET_KEY = st.secrets["SUPABASE_SECRET_KEY"]

except KeyError as error:
    st.error(
        "Falta una credencial en los Secrets de Streamlit. "
        f"Credencial faltante: {error}"
    )
    st.stop()


# =========================================================
# CONEXIÓN CON SUPABASE
# =========================================================

try:
    supabase: Client = create_client(
        SUPABASE_URL,
        SUPABASE_SECRET_KEY
    )

except Exception as error:
    st.error(
        "No fue posible iniciar la conexión con Supabase."
    )
    st.exception(error)
    st.stop()


# =========================================================
# CONFIGURACIÓN API-FOOTBALL
# =========================================================

BASE_URL = "https://v3.football.api-sports.io"

HEADERS_API_FOOTBALL = {
    "x-apisports-key": API_FOOTBALL_KEY
}


# =========================================================
# FUNCIONES DE FECHA
# =========================================================

def ahora_utc() -> datetime:
    """
    Retorna la fecha y hora actual en UTC.
    """
    return datetime.now(timezone.utc)


def convertir_fecha_supabase(fecha_texto: str) -> datetime:
    """
    Convierte una fecha recibida desde Supabase
    en un objeto datetime con zona horaria.
    """
    return datetime.fromisoformat(
        fecha_texto.replace("Z", "+00:00")
    )


# =========================================================
# FUNCIONES DE CACHÉ PERMANENTE
# =========================================================

def leer_cache(cache_key: str):
    """
    Busca una respuesta vigente en Supabase.

    Retorna:
    - response_data cuando existe y sigue vigente.
    - None cuando no existe o ya venció.
    """

    try:
        resultado = (
            supabase
            .table("api_cache")
            .select("response_data, expires_at")
            .eq("cache_key", cache_key)
            .limit(1)
            .execute()
        )

        if not resultado.data:
            return None

        registro = resultado.data[0]

        fecha_vencimiento = convertir_fecha_supabase(
            registro["expires_at"]
        )

        if fecha_vencimiento <= ahora_utc():
            return None

        return registro["response_data"]

    except Exception as error:
        st.warning(
            "No fue posible leer temporalmente la base de datos. "
            "Se intentará consultar API-Football."
        )

        st.sidebar.caption(
            f"Detalle de lectura: {error}"
        )

        return None


def guardar_cache(
    cache_key: str,
    endpoint: str,
    parametros: dict,
    response_data: dict,
    horas_vigencia: int
):
    """
    Guarda o actualiza una respuesta de API-Football
    dentro de Supabase.
    """

    fecha_creacion = ahora_utc()

    fecha_vencimiento = (
        fecha_creacion
        + timedelta(hours=horas_vigencia)
    )

    registro = {
        "cache_key": cache_key,
        "endpoint": endpoint,
        "parameters": parametros,
        "response_data": response_data,
        "created_at": fecha_creacion.isoformat(),
        "expires_at": fecha_vencimiento.isoformat()
    }

    try:
        (
            supabase
            .table("api_cache")
            .upsert(
                registro,
                on_conflict="cache_key"
            )
            .execute()
        )

        return True

    except Exception as error:
        st.warning(
            "Los partidos fueron consultados, pero no fue posible "
            "guardarlos en Supabase."
        )

        st.sidebar.caption(
            f"Detalle de guardado: {error}"
        )

        return False


# =========================================================
# VERIFICAR CONEXIÓN CON SUPABASE
# =========================================================

def comprobar_supabase() -> bool:
    """
    Realiza una consulta mínima para confirmar
    que Supabase está conectado.
    """

    try:
        (
            supabase
            .table("api_cache")
            .select("id")
            .limit(1)
            .execute()
        )

        return True

    except Exception:
        return False


try:
    prueba = (
        supabase
        .table("api_cache")
        .select("*")
        .limit(1)
        .execute()
    )

    st.sidebar.success("✅ Base de datos conectada")

except Exception as e:
    st.sidebar.error("❌ No se pudo conectar")
    st.exception(e)


# =========================================================
# CONSULTAR PARTIDOS
# =========================================================

def consultar_partidos(fecha_consulta: str):
    """
    Flujo:

    1. Busca la fecha en Supabase.
    2. Si existe y está vigente, la reutiliza.
    3. Si no existe, consulta API-Football.
    4. Guarda la respuesta en Supabase.
    """

    cache_key = f"fixtures_date_{fecha_consulta}"

    # Primero buscar en Supabase
    datos_guardados = leer_cache(cache_key)

    if datos_guardados is not None:
        return datos_guardados, "Base de datos"

    # Si no existe, consultar API-Football
    endpoint = "/fixtures"

    parametros = {
        "date": fecha_consulta
    }

    respuesta = requests.get(
        f"{BASE_URL}{endpoint}",
        headers=HEADERS_API_FOOTBALL,
        params=parametros,
        timeout=30
    )

    respuesta.raise_for_status()

    datos = respuesta.json()

    if datos.get("errors"):
        return datos, "API-Football"

    # Los partidos de una fecha quedan vigentes una hora
    guardar_cache(
        cache_key=cache_key,
        endpoint=endpoint,
        parametros=parametros,
        response_data=datos,
        horas_vigencia=1
    )

    return datos, "API-Football"


# =========================================================
# CONSTRUIR TABLA DE PARTIDOS
# =========================================================

def construir_tabla_partidos(datos_api: dict) -> pd.DataFrame:
    """
    Convierte la respuesta de API-Football
    en una tabla entendible.
    """

    registros = []

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        liga = elemento.get("league", {})
        equipos = elemento.get("teams", {})

        equipo_local = equipos.get("home", {})
        equipo_visitante = equipos.get("away", {})

        registros.append({
            "ID partido": fixture.get("id"),
            "Fecha": fixture.get("date"),
            "País": liga.get("country"),
            "Liga": liga.get("name"),
            "Local": equipo_local.get("name"),
            "Visitante": equipo_visitante.get("name"),
            "Estado": fixture.get("status", {}).get("short"),
            "ID local": equipo_local.get("id"),
            "ID visitante": equipo_visitante.get("id"),
            "Logo local": equipo_local.get("logo"),
            "Logo visitante": equipo_visitante.get("logo")
        })

    return pd.DataFrame(registros)


# =========================================================
# SELECTOR DE FECHA
# =========================================================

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


# =========================================================
# BOTÓN BUSCAR PARTIDOS
# =========================================================

if st.button(
    "Buscar partidos",
    type="primary",
    use_container_width=True
):
    try:
        with st.spinner("Consultando partidos..."):
            datos, fuente_datos = consultar_partidos(
                fecha_seleccionada.isoformat()
            )

        errores_api = datos.get("errors", {})

        if errores_api:
            st.error(
                f"API-Football devolvió este error: "
                f"{errores_api}"
            )

        else:
            tabla_partidos = construir_tabla_partidos(datos)

            if tabla_partidos.empty:
                st.warning(
                    "No se encontraron partidos disponibles "
                    "para la fecha seleccionada."
                )

            else:
                st.session_state["partidos"] = tabla_partidos

                st.session_state["fecha_busqueda"] = (
                    fecha_seleccionada.isoformat()
                )

                st.session_state["fuente_datos"] = fuente_datos

                st.success(
                    f"Se encontraron "
                    f"{len(tabla_partidos)} partidos."
                )

                st.caption(
                    f"Fuente de los datos: {fuente_datos}"
                )

    except requests.exceptions.Timeout:
        st.error(
            "API-Football tardó demasiado en responder. "
            "Intenta nuevamente."
        )

    except requests.exceptions.HTTPError as error:
        st.error(
            "API-Football respondió con un error."
        )
        st.exception(error)

    except requests.exceptions.RequestException as error:
        st.error(
            "No fue posible conectarse con API-Football."
        )
        st.exception(error)

    except Exception as error:
        st.error(
            "Ocurrió un error inesperado al buscar los partidos."
        )
        st.exception(error)


# =========================================================
# MOSTRAR PARTIDOS GUARDADOS EN LA SESIÓN
# =========================================================

if "partidos" in st.session_state:
    tabla = st.session_state["partidos"].copy()

    st.divider()
    st.subheader("Partidos disponibles")

    if "fuente_datos" in st.session_state:
        st.caption(
            f"Datos cargados desde: "
            f"{st.session_state['fuente_datos']}"
        )

    columna_pais, columna_liga = st.columns(2)

    # -----------------------------------------------------
    # FILTRO POR PAÍS
    # -----------------------------------------------------

    with columna_pais:
        paises = sorted(
            tabla["País"]
            .dropna()
            .unique()
            .tolist()
        )

        pais_seleccionado = st.selectbox(
            "Filtrar por país",
            options=["Todos"] + paises
        )

    tabla_filtrada = tabla.copy()

    if pais_seleccionado != "Todos":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["País"]
            == pais_seleccionado
        ]

    # -----------------------------------------------------
    # FILTRO POR LIGA
    # -----------------------------------------------------

    with columna_liga:
        ligas = sorted(
            tabla_filtrada["Liga"]
            .dropna()
            .unique()
            .tolist()
        )

        liga_seleccionada = st.selectbox(
            "Filtrar por liga",
            options=["Todas"] + ligas
        )

    if liga_seleccionada != "Todas":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["Liga"]
            == liga_seleccionada
        ]

    # -----------------------------------------------------
    # BUSCADOR DE EQUIPOS
    # -----------------------------------------------------

    busqueda_equipo = st.text_input(
        "Buscar un equipo",
        placeholder=(
            "Ejemplo: Santa Fe, Nacional, Benfica, Flamengo..."
        )
    )

    if busqueda_equipo:
        filtro_equipo = (
            tabla_filtrada["Local"].str.contains(
                busqueda_equipo,
                case=False,
                na=False
            )
            |
            tabla_filtrada["Visitante"].str.contains(
                busqueda_equipo,
                case=False,
                na=False
            )
        )

        tabla_filtrada = tabla_filtrada[
            filtro_equipo
        ]

    # -----------------------------------------------------
    # MOSTRAR TABLA
    # -----------------------------------------------------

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

        tabla_filtrada = tabla_filtrada.reset_index(
            drop=True
        )

        opciones_partidos = []

        for indice, fila in tabla_filtrada.iterrows():
            opciones_partidos.append(
                f"{indice} | "
                f"{fila['Liga']} | "
                f"{fila['Local']} vs "
                f"{fila['Visitante']}"
            )

        partido_seleccionado = st.selectbox(
            "Selecciona el partido que deseas analizar",
            options=opciones_partidos
        )

        indice_partido = int(
            partido_seleccionado
            .split("|")[0]
            .strip()
        )

        partido = tabla_filtrada.iloc[
            indice_partido
        ]

        # -------------------------------------------------
        # PARTIDO SELECCIONADO
        # -------------------------------------------------

        st.divider()
        st.subheader("Partido seleccionado")

        columna_local, columna_vs, columna_visitante = (
            st.columns([4, 1, 4])
        )

        with columna_local:
            if partido.get("Logo local"):
                st.image(
                    partido["Logo local"],
                    width=70
                )

            st.metric(
                "Equipo local",
                partido["Local"]
            )

        with columna_vs:
            st.markdown("## VS")

        with columna_visitante:
            if partido.get("Logo visitante"):
                st.image(
                    partido["Logo visitante"],
                    width=70
                )

            st.metric(
                "Equipo visitante",
                partido["Visitante"]
            )

        st.write(
            f"**Liga:** {partido['Liga']}"
        )

        st.write(
            f"**País:** {partido['País']}"
        )

        st.write(
            f"**Estado:** {partido['Estado']}"
        )

        # -------------------------------------------------
        # BOTÓN ANALIZAR
        # -------------------------------------------------

        if st.button(
            "Analizar partido",
            use_container_width=True
        ):
            st.session_state[
                "partido_seleccionado"
            ] = partido.to_dict()

            st.success(
                "Partido seleccionado correctamente."
            )

            st.info(
                "La conexión con Supabase ya está lista. "
                "En la siguiente mejora se guardarán y reutilizarán "
                "los últimos partidos de ambos equipos, los "
                "enfrentamientos directos y el análisis."
            )
