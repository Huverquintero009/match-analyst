from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math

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
    layout="wide",
)

st.title("⚽ Match Analyst — Beta")
st.caption(
    "Consulta los partidos de hoy, mañana o pasado mañana "
    "y analiza la forma reciente disponible de ambos equipos."
)

ZONA_COLOMBIA = ZoneInfo("America/Bogota")
FOOTBALL_DATA_URL = "https://api.football-data.org/v4"


# =========================================================
# CREDENCIALES
# =========================================================

try:
    FOOTBALL_DATA_API_KEY = str(
        st.secrets["FOOTBALL_DATA_API_KEY"]
    ).strip()

    SUPABASE_URL = str(
        st.secrets["SUPABASE_URL"]
    ).strip()

    SUPABASE_SECRET_KEY = str(
        st.secrets["SUPABASE_SECRET_KEY"]
    ).strip()

except KeyError as error:
    st.error(
        "Falta una credencial en Streamlit Secrets: "
        f"{error}"
    )
    st.stop()


HEADERS_FOOTBALL_DATA = {
    "X-Auth-Token": FOOTBALL_DATA_API_KEY
}


# =========================================================
# SUPABASE
# =========================================================

try:
    supabase: Client = create_client(
        SUPABASE_URL,
        SUPABASE_SECRET_KEY,
    )
except Exception as error:
    st.error("No fue posible conectar con Supabase.")
    st.exception(error)
    st.stop()


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def leer_cache(cache_key: str):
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
        vencimiento = datetime.fromisoformat(
            registro["expires_at"].replace("Z", "+00:00")
        )

        if vencimiento <= ahora_utc():
            return None

        return registro["response_data"]

    except Exception:
        return None


def guardar_cache(
    cache_key: str,
    endpoint: str,
    parametros: dict,
    datos: dict,
    horas_vigencia: int,
) -> None:
    creado = ahora_utc()
    vence = creado + timedelta(hours=horas_vigencia)

    registro = {
        "cache_key": cache_key,
        "endpoint": endpoint,
        "parameters": parametros,
        "response_data": datos,
        "created_at": creado.isoformat(),
        "expires_at": vence.isoformat(),
    }

    try:
        (
            supabase
            .table("api_cache")
            .upsert(
                registro,
                on_conflict="cache_key",
            )
            .execute()
        )
    except Exception:
        pass


def comprobar_supabase() -> bool:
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


if comprobar_supabase():
    st.sidebar.success("✅ Base de datos conectada")
else:
    st.sidebar.warning("⚠️ Supabase no disponible")


# =========================================================
# UTILIDADES
# =========================================================

def hoy_colombia():
    return datetime.now(ZONA_COLOMBIA).date()


def formatear_fecha(fecha_texto: str | None) -> str:
    if not fecha_texto:
        return "Sin fecha"

    try:
        fecha = datetime.fromisoformat(
            fecha_texto.replace("Z", "+00:00")
        )

        return fecha.astimezone(
            ZONA_COLOMBIA
        ).strftime("%d/%m/%Y %I:%M %p")

    except Exception:
        return fecha_texto


def peticion_football_data(
    endpoint: str,
    parametros: dict | None = None,
) -> tuple[dict, str | None]:
    try:
        respuesta = requests.get(
            f"{FOOTBALL_DATA_URL}{endpoint}",
            headers=HEADERS_FOOTBALL_DATA,
            params=parametros or {},
            timeout=30,
        )
    except requests.exceptions.Timeout:
        return {}, "Football-Data tardó demasiado en responder."
    except requests.exceptions.RequestException as error:
        return {}, f"No fue posible conectar con Football-Data: {error}"

    try:
        datos = respuesta.json()
    except ValueError:
        return {}, "Football-Data devolvió una respuesta inválida."

    if respuesta.status_code != 200:
        mensaje = (
            datos.get("message")
            or datos.get("error")
            or f"HTTP {respuesta.status_code}"
        )
        return {}, mensaje

    return datos, None


# =========================================================
# PARTIDOS POR FECHA
# =========================================================

def consultar_partidos_fecha(
    fecha_consulta: str,
) -> tuple[list[dict], str]:
    cache_key = f"beta_fecha_{fecha_consulta}"
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado.get("matches", []), "Base de datos"

    datos, error = peticion_football_data(
        "/matches",
        {
            "dateFrom": fecha_consulta,
            "dateTo": fecha_consulta,
        },
    )

    if error:
        return [], error

    partidos = datos.get("matches", [])

    guardar_cache(
        cache_key=cache_key,
        endpoint="football-data:/matches",
        parametros={
            "dateFrom": fecha_consulta,
            "dateTo": fecha_consulta,
        },
        datos={"matches": partidos},
        horas_vigencia=2,
    )

    return partidos, "Football-Data"


def construir_tabla_partidos(
    partidos: list[dict],
) -> pd.DataFrame:
    registros = []

    for partido in partidos:
        local = partido.get("homeTeam") or {}
        visitante = partido.get("awayTeam") or {}
        competicion = partido.get("competition") or {}
        area = partido.get("area") or {}

        registros.append({
            "ID partido": partido.get("id"),
            "Fecha original": partido.get("utcDate"),
            "Fecha": formatear_fecha(partido.get("utcDate")),
            "País": area.get("name") or "N/D",
            "Liga": competicion.get("name") or "N/D",
            "Local": local.get("name") or local.get("shortName"),
            "Visitante": visitante.get("name") or visitante.get("shortName"),
            "ID local": local.get("id"),
            "ID visitante": visitante.get("id"),
            "Logo local": local.get("crest"),
            "Logo visitante": visitante.get("crest"),
            "Estado": partido.get("status") or "N/D",
        })

    return pd.DataFrame(registros)


# =========================================================
# HISTORIAL SIMPLE
# =========================================================

def consultar_historial_equipo(
    equipo_id: int,
    cantidad: int = 5,
) -> tuple[list[dict], str]:
    cache_key = f"beta_historial_{equipo_id}_{cantidad}"
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado.get("matches", []), "Base de datos"

    datos, error = peticion_football_data(
        f"/teams/{equipo_id}/matches",
        {
            "status": "FINISHED",
            "limit": cantidad,
        },
    )

    if error:
        return [], error

    partidos = datos.get("matches", [])[-cantidad:]

    if partidos:
        guardar_cache(
            cache_key=cache_key,
            endpoint=f"football-data:/teams/{equipo_id}/matches",
            parametros={
                "status": "FINISHED",
                "limit": cantidad,
            },
            datos={"matches": partidos},
            horas_vigencia=12,
        )

    return partidos, "Football-Data"


def analizar_historial(
    partidos: list[dict],
    equipo_id: int,
) -> tuple[pd.DataFrame, dict | None]:
    registros = []

    for partido in partidos:
        local = partido.get("homeTeam") or {}
        visitante = partido.get("awayTeam") or {}
        score = partido.get("score") or {}
        full_time = score.get("fullTime") or {}

        goles_local = full_time.get("home")
        goles_visitante = full_time.get("away")

        if goles_local is None or goles_visitante is None:
            continue

        es_local = local.get("id") == equipo_id

        if es_local:
            goles_favor = goles_local
            goles_contra = goles_visitante
            condicion = "Local"
        else:
            goles_favor = goles_visitante
            goles_contra = goles_local
            condicion = "Visitante"

        if goles_favor > goles_contra:
            resultado = "G"
            forma = "🟢"
        elif goles_favor == goles_contra:
            resultado = "E"
            forma = "🟡"
        else:
            resultado = "P"
            forma = "🔴"

        total_goles = goles_local + goles_visitante
        competicion = partido.get("competition") or {}

        registros.append({
            "Fecha": formatear_fecha(
                partido.get("utcDate")
            ).split(" ")[0],
            "Liga": competicion.get("name") or "N/D",
            "Local": local.get("name"),
            "Marcador": f"{goles_local} - {goles_visitante}",
            "Visitante": visitante.get("name"),
            "Condición": condicion,
            "Resultado": resultado,
            "Forma": forma,
            "Goles favor": goles_favor,
            "Goles contra": goles_contra,
            "Goles totales": total_goles,
            "Más 1.5": int(total_goles >= 2),
            "Ambos marcan": int(
                goles_local > 0 and goles_visitante > 0
            ),
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    partidos_contados = len(tabla)
    victorias = int((tabla["Resultado"] == "G").sum())
    empates = int((tabla["Resultado"] == "E").sum())
    derrotas = int((tabla["Resultado"] == "P").sum())

    resumen = {
        "partidos": partidos_contados,
        "victorias": victorias,
        "empates": empates,
        "derrotas": derrotas,
        "puntos_promedio": round(
            (victorias * 3 + empates) / partidos_contados,
            2,
        ),
        "promedio_favor": round(
            tabla["Goles favor"].mean(),
            2,
        ),
        "promedio_contra": round(
            tabla["Goles contra"].mean(),
            2,
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100,
            1,
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100,
            1,
        ),
        "forma": " ".join(
            tabla["Forma"].tolist()
        ),
    }

    return tabla, resumen


# =========================================================
# PROBABILIDADES
# =========================================================

def poisson(media: float, goles: int) -> float:
    return (
        math.exp(-media)
        * media ** goles
        / math.factorial(goles)
    )


def calcular_probabilidades(
    resumen_local: dict,
    resumen_visitante: dict,
) -> dict:
    media_local = (
        resumen_local["promedio_favor"]
        + resumen_visitante["promedio_contra"]
    ) / 2

    media_visitante = (
        resumen_visitante["promedio_favor"]
        + resumen_local["promedio_contra"]
    ) / 2

    media_local = max(0.1, min(media_local, 4.0))
    media_visitante = max(0.1, min(media_visitante, 4.0))

    matriz = {}

    for goles_local in range(7):
        for goles_visitante in range(7):
            matriz[(goles_local, goles_visitante)] = (
                poisson(media_local, goles_local)
                * poisson(media_visitante, goles_visitante)
            )

    prob_local = sum(
        p for (gl, gv), p in matriz.items()
        if gl > gv
    )

    prob_empate = sum(
        p for (gl, gv), p in matriz.items()
        if gl == gv
    )

    prob_visitante = sum(
        p for (gl, gv), p in matriz.items()
        if gv > gl
    )

    prob_mas_15 = sum(
        p for (gl, gv), p in matriz.items()
        if gl + gv >= 2
    )

    prob_btts = sum(
        p for (gl, gv), p in matriz.items()
        if gl > 0 and gv > 0
    )

    marcador = max(matriz, key=matriz.get)

    tendencia_mas_15 = (
        resumen_local["porcentaje_mas_15"]
        + resumen_visitante["porcentaje_mas_15"]
    ) / 2

    tendencia_btts = (
        resumen_local["porcentaje_btts"]
        + resumen_visitante["porcentaje_btts"]
    ) / 2

    return {
        "local": round(prob_local * 100, 1),
        "empate": round(prob_empate * 100, 1),
        "visitante": round(prob_visitante * 100, 1),
        "mas_15": round(
            prob_mas_15 * 100 * 0.55
            + tendencia_mas_15 * 0.45,
            1,
        ),
        "btts": round(
            prob_btts * 100 * 0.55
            + tendencia_btts * 0.45,
            1,
        ),
        "goles_esperados_local": round(media_local, 2),
        "goles_esperados_visitante": round(media_visitante, 2),
        "marcador": f"{marcador[0]} - {marcador[1]}",
    }


def generar_recomendacion(
    probabilidades: dict,
) -> tuple[str, float, str]:
    mercados = {
        "Más de 1.5 goles": probabilidades["mas_15"],
        "Ambos equipos marcan": probabilidades["btts"],
        "Victoria local": probabilidades["local"],
        "Empate": probabilidades["empate"],
        "Victoria visitante": probabilidades["visitante"],
    }

    mercado = max(mercados, key=mercados.get)
    probabilidad = mercados[mercado]

    if probabilidad >= 75:
        confianza = "Alta"
    elif probabilidad >= 62:
        confianza = "Media"
    else:
        confianza = "Baja"

    return mercado, probabilidad, confianza


def generar_texto(
    local: str,
    visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    probabilidades: dict,
    mercado: str,
    probabilidad: float,
) -> str:
    if (
        resumen_local["puntos_promedio"]
        > resumen_visitante["puntos_promedio"] + 0.4
    ):
        forma = f"{local} llega con mejor forma reciente."
    elif (
        resumen_visitante["puntos_promedio"]
        > resumen_local["puntos_promedio"] + 0.4
    ):
        forma = f"{visitante} llega con mejor forma reciente."
    else:
        forma = "Los equipos muestran una forma reciente equilibrada."

    return (
        f"{forma} "
        f"{local} promedia "
        f"{resumen_local['promedio_favor']} goles a favor y "
        f"{resumen_local['promedio_contra']} recibidos. "
        f"{visitante} promedia "
        f"{resumen_visitante['promedio_favor']} goles a favor y "
        f"{resumen_visitante['promedio_contra']} recibidos. "
        f"El marcador estadístico estimado es "
        f"{probabilidades['marcador']}. "
        f"La tendencia principal es **{mercado}**, "
        f"con una probabilidad estimada de {probabilidad}%."
    )


def mostrar_equipo(
    nombre: str,
    tabla: pd.DataFrame,
    resumen: dict,
) -> None:
    st.markdown(f"### {nombre}")
    st.markdown(
        f"**Forma reciente:** {resumen['forma']}"
    )

    c1, c2, c3 = st.columns(3)

    c1.metric("Victorias", resumen["victorias"])
    c2.metric("Empates", resumen["empates"])
    c3.metric("Derrotas", resumen["derrotas"])

    c4, c5, c6 = st.columns(3)

    c4.metric(
        "Goles a favor",
        resumen["promedio_favor"],
    )
    c5.metric(
        "Goles recibidos",
        resumen["promedio_contra"],
    )
    c6.metric(
        "Más de 1.5",
        f"{resumen['porcentaje_mas_15']}%",
    )

    st.dataframe(
        tabla[
            [
                "Fecha",
                "Liga",
                "Local",
                "Marcador",
                "Visitante",
                "Condición",
                "Resultado",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )


# =========================================================
# SELECTOR: HOY, MAÑANA Y PASADO MAÑANA
# =========================================================

hoy = hoy_colombia()

opciones_fecha = {
    "Hoy": hoy,
    "Mañana": hoy + timedelta(days=1),
    "Pasado mañana": hoy + timedelta(days=2),
}

dia_seleccionado = st.radio(
    "Selecciona el día",
    options=list(opciones_fecha.keys()),
    horizontal=True,
)

fecha_seleccionada = opciones_fecha[dia_seleccionado]

st.write(
    f"**Fecha seleccionada:** "
    f"{fecha_seleccionada.strftime('%d/%m/%Y')}"
)


# =========================================================
# BUSCAR PARTIDOS
# =========================================================

if st.button(
    "Buscar partidos",
    type="primary",
    use_container_width=True,
):
    with st.spinner("Buscando partidos disponibles..."):
        partidos, fuente = consultar_partidos_fecha(
            fecha_seleccionada.isoformat()
        )

        tabla = construir_tabla_partidos(
            partidos
        )

    if tabla.empty:
        st.warning(
            "No se encontraron partidos disponibles para "
            "la fecha seleccionada en las competiciones "
            "incluidas por Football-Data."
        )
        st.caption(
            f"Respuesta: {fuente}"
        )
    else:
        st.session_state["partidos"] = tabla
        st.session_state["fuente"] = fuente
        st.session_state["fecha_busqueda"] = (
            fecha_seleccionada.isoformat()
        )

        st.success(
            f"Se encontraron {len(tabla)} partidos."
        )


# =========================================================
# MOSTRAR PARTIDOS
# =========================================================

if "partidos" in st.session_state:
    tabla = st.session_state["partidos"].copy()

    st.divider()
    st.subheader("Partidos disponibles")
    st.caption(
        f"Fuente: {st.session_state.get('fuente', 'N/D')}"
    )

    c1, c2 = st.columns(2)

    with c1:
        paises = sorted(
            tabla["País"]
            .dropna()
            .unique()
            .tolist()
        )

        pais = st.selectbox(
            "Filtrar por país",
            ["Todos"] + paises,
        )

    filtrada = tabla.copy()

    if pais != "Todos":
        filtrada = filtrada[
            filtrada["País"] == pais
        ]

    with c2:
        ligas = sorted(
            filtrada["Liga"]
            .dropna()
            .unique()
            .tolist()
        )

        liga = st.selectbox(
            "Filtrar por liga",
            ["Todas"] + ligas,
        )

    if liga != "Todas":
        filtrada = filtrada[
            filtrada["Liga"] == liga
        ]

    busqueda = st.text_input(
        "Buscar equipo",
        placeholder="Ejemplo: Arsenal, Barcelona...",
    )

    if busqueda:
        filtro = (
            filtrada["Local"].str.contains(
                busqueda,
                case=False,
                na=False,
            )
            |
            filtrada["Visitante"].str.contains(
                busqueda,
                case=False,
                na=False,
            )
        )

        filtrada = filtrada[filtro]

    if filtrada.empty:
        st.warning(
            "No hay partidos con esos filtros."
        )
    else:
        st.dataframe(
            filtrada[
                [
                    "Fecha",
                    "País",
                    "Liga",
                    "Local",
                    "Visitante",
                    "Estado",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

        filtrada = filtrada.reset_index(drop=True)

        opciones = [
            (
                f"{indice} | {fila['Liga']} | "
                f"{fila['Local']} vs {fila['Visitante']}"
            )
            for indice, fila in filtrada.iterrows()
        ]

        seleccion = st.selectbox(
            "Selecciona el partido",
            opciones,
        )

        indice = int(
            seleccion.split("|")[0].strip()
        )

        partido = filtrada.iloc[indice]

        st.divider()
        st.subheader("Partido seleccionado")

        local_col, vs_col, visitante_col = st.columns(
            [4, 1, 4]
        )

        with local_col:
            if partido.get("Logo local"):
                st.image(
                    partido["Logo local"],
                    width=80,
                )

            st.metric(
                "Local",
                partido["Local"],
            )

        with vs_col:
            st.markdown("## VS")

        with visitante_col:
            if partido.get("Logo visitante"):
                st.image(
                    partido["Logo visitante"],
                    width=80,
                )

            st.metric(
                "Visitante",
                partido["Visitante"],
            )

        st.write(f"**Fecha:** {partido['Fecha']}")
        st.write(f"**Liga:** {partido['Liga']}")
        st.write(f"**País:** {partido['País']}")

        if st.button(
            "Analizar partido",
            type="primary",
            use_container_width=True,
        ):
            progreso = st.progress(0)
            mensaje = st.empty()

            mensaje.write(
                "Consultando últimos partidos del local..."
            )
            progreso.progress(25)

            historial_local, fuente_local = (
                consultar_historial_equipo(
                    int(partido["ID local"]),
                    5,
                )
            )

            mensaje.write(
                "Consultando últimos partidos del visitante..."
            )
            progreso.progress(50)

            historial_visitante, fuente_visitante = (
                consultar_historial_equipo(
                    int(partido["ID visitante"]),
                    5,
                )
            )

            tabla_local, resumen_local = analizar_historial(
                historial_local,
                int(partido["ID local"]),
            )

            tabla_visitante, resumen_visitante = analizar_historial(
                historial_visitante,
                int(partido["ID visitante"]),
            )

            if resumen_local is None or resumen_visitante is None:
                progreso.empty()
                mensaje.empty()

                problemas = []

                if resumen_local is None:
                    problemas.append(
                        f"{partido['Local']}: "
                        f"{len(historial_local)} partidos recibidos."
                    )

                if resumen_visitante is None:
                    problemas.append(
                        f"{partido['Visitante']}: "
                        f"{len(historial_visitante)} partidos recibidos."
                    )

                st.warning(
                    "No hay suficientes resultados finalizados "
                    "para generar el análisis de este partido.\n\n"
                    + "\n\n".join(problemas)
                )
            else:
                mensaje.write(
                    "Calculando tendencias..."
                )
                progreso.progress(75)

                probabilidades = calcular_probabilidades(
                    resumen_local,
                    resumen_visitante,
                )

                mercado, probabilidad, confianza = generar_recomendacion(
                    probabilidades
                )

                texto = generar_texto(
                    partido["Local"],
                    partido["Visitante"],
                    resumen_local,
                    resumen_visitante,
                    probabilidades,
                    mercado,
                    probabilidad,
                )

                st.session_state["analisis"] = {
                    "partido": partido.to_dict(),
                    "tabla_local": tabla_local,
                    "tabla_visitante": tabla_visitante,
                    "resumen_local": resumen_local,
                    "resumen_visitante": resumen_visitante,
                    "probabilidades": probabilidades,
                    "mercado": mercado,
                    "probabilidad": probabilidad,
                    "confianza": confianza,
                    "texto": texto,
                    "fuentes": {
                        "local": fuente_local,
                        "visitante": fuente_visitante,
                    },
                }

                progreso.progress(100)
                mensaje.success("Análisis completado.")


# =========================================================
# RESULTADO DEL ANÁLISIS
# =========================================================

if "analisis" in st.session_state:
    analisis = st.session_state["analisis"]
    partido = analisis["partido"]

    st.divider()
    st.header("📊 Análisis básico")

    st.caption(
        f"Local: {analisis['fuentes']['local']} | "
        f"Visitante: {analisis['fuentes']['visitante']}"
    )

    tab_local, tab_visitante = st.tabs(
        [
            partido["Local"],
            partido["Visitante"],
        ]
    )

    with tab_local:
        mostrar_equipo(
            partido["Local"],
            analisis["tabla_local"],
            analisis["resumen_local"],
        )

    with tab_visitante:
        mostrar_equipo(
            partido["Visitante"],
            analisis["tabla_visitante"],
            analisis["resumen_visitante"],
        )

    st.divider()
    st.subheader("📈 Probabilidades estimadas")

    probabilidades = analisis["probabilidades"]

    p1, p2, p3 = st.columns(3)

    p1.metric(
        "Gana local",
        f"{probabilidades['local']}%",
    )
    p2.metric(
        "Empate",
        f"{probabilidades['empate']}%",
    )
    p3.metric(
        "Gana visitante",
        f"{probabilidades['visitante']}%",
    )

    p4, p5 = st.columns(2)

    p4.metric(
        "Más de 1.5 goles",
        f"{probabilidades['mas_15']}%",
    )
    p5.metric(
        "Ambos marcan",
        f"{probabilidades['btts']}%",
    )

    st.write(
        f"**Marcador estadístico probable:** "
        f"{probabilidades['marcador']}"
    )

    st.divider()
    st.subheader("🤖 Lectura del partido")
    st.info(
        analisis["texto"]
    )

    st.subheader("🎯 Tendencia principal")
    st.success(
        f"**{analisis['mercado']}**\n\n"
        f"Probabilidad estimada: "
        f"**{analisis['probabilidad']}%**\n\n"
        f"Confianza: **{analisis['confianza']}**"
    )

    st.warning(
        "Esta beta utiliza únicamente los últimos resultados "
        "disponibles. Las probabilidades son estimaciones y "
        "no garantizan el resultado."
    )
