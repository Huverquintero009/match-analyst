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
    layout="wide"
)

st.title("⚽ Match Analyst — Beta")
st.caption(
    "Partidos, estadísticas, tendencias y recomendaciones "
    "basadas en datos."
)


# =========================================================
# CREDENCIALES
# =========================================================

try:
    API_FOOTBALL_KEY = str(
        st.secrets.get("API_FOOTBALL_KEY", "")
    ).strip()

    FOOTBALL_DATA_API_KEY = str(
        st.secrets["FOOTBALL_DATA_API_KEY"]
    ).strip()

    SUPABASE_URL = st.secrets["SUPABASE_URL"]
    SUPABASE_SECRET_KEY = st.secrets["SUPABASE_SECRET_KEY"]

except KeyError as error:
    st.error(
        "Falta una credencial en Streamlit Secrets. "
        f"Credencial faltante: {error}"
    )
    st.stop()


# =========================================================
# CONEXIONES
# =========================================================

try:
    supabase: Client = create_client(
        SUPABASE_URL,
        SUPABASE_SECRET_KEY
    )

except Exception as error:
    st.error("No fue posible iniciar Supabase.")
    st.exception(error)
    st.stop()


BASE_URL = "https://v3.football.api-sports.io"

HEADERS_API = {
    "x-apisports-key": API_FOOTBALL_KEY
}

FOOTBALL_DATA_BASE_URL = "https://api.football-data.org/v4"

HEADERS_FOOTBALL_DATA = {
    "X-Auth-Token": FOOTBALL_DATA_API_KEY
}
ZONA_COLOMBIA = ZoneInfo("America/Bogota")

ESTADOS_FINALIZADOS = {
    "FT",
    "AET",
    "PEN"
}

# =========================================================
# FUNCIONES DE FECHA
# =========================================================

def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def hoy_colombia():
    return datetime.now(ZONA_COLOMBIA).date()


def convertir_fecha_supabase(fecha_texto: str) -> datetime:
    return datetime.fromisoformat(
        fecha_texto.replace("Z", "+00:00")
    )


def formatear_fecha_partido(fecha_texto: str) -> str:
    try:
        fecha = datetime.fromisoformat(
            fecha_texto.replace("Z", "+00:00")
        )

        fecha_colombia = fecha.astimezone(ZONA_COLOMBIA)

        return fecha_colombia.strftime(
            "%d/%m/%Y %I:%M %p"
        )

    except Exception:
        return fecha_texto or "Sin fecha"


# =========================================================
# SUPABASE: COMPROBAR CONEXIÓN
# =========================================================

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
    st.sidebar.error("❌ No se pudo conectar con Supabase")

# 👇 NUEVO: checkbox para activar el modo debug
modo_debug = st.sidebar.checkbox("🔧 Modo debug (ver respuestas crudas)")
# =========================================================
# DIAGNÓSTICO DE API-FOOTBALL
# =========================================================

if st.sidebar.button("Probar conexión API-Football"):
    try:
        clave_limpia = str(API_FOOTBALL_KEY).strip()

        respuesta_status = requests.get(
            f"{BASE_URL}/status",
            headers={
                "x-apisports-key": clave_limpia
            },
            timeout=30
        )

        datos_status = respuesta_status.json()

        st.sidebar.write(
            f"HTTP: {respuesta_status.status_code}"
        )

        # Solo muestra una pequeña referencia, nunca la clave completa
        st.sidebar.write(
            f"Clave cargada: {clave_limpia[:4]}..."
            f"{clave_limpia[-4:]}"
        )

        if datos_status.get("errors"):
            st.sidebar.error(
                f"API-Football respondió: "
                f"{datos_status['errors']}"
            )
        else:
            st.sidebar.success(
                "API-Football conectada correctamente"
            )

            st.sidebar.json(datos_status)

    except Exception as error:
        st.sidebar.error(
            f"Error probando API-Football: {error}"
        )


# =========================================================
# DIAGNÓSTICO DE FOOTBALL-DATA
# =========================================================

if st.sidebar.button("Probar conexión Football-Data"):
    try:
        respuesta = requests.get(
            f"{FOOTBALL_DATA_BASE_URL}/matches",
            headers=HEADERS_FOOTBALL_DATA,
            timeout=30
        )

        st.sidebar.write(
            f"HTTP Football-Data: {respuesta.status_code}"
        )

        try:
            datos = respuesta.json()
        except ValueError:
            datos = {
                "error": "La respuesta no llegó en formato JSON.",
                "contenido": respuesta.text[:500]
            }

        if respuesta.status_code == 200:
            st.sidebar.success(
                "Football-Data conectada correctamente"
            )

            st.sidebar.write(
                f"Partidos recibidos: "
                f"{len(datos.get('matches', []))}"
            )

            if modo_debug:
                st.sidebar.json(datos)

        else:
            st.sidebar.error(
                "Football-Data devolvió un error."
            )
            st.sidebar.json(datos)

    except requests.exceptions.Timeout:
        st.sidebar.error(
            "Football-Data tardó demasiado en responder."
        )

    except Exception as error:
        st.sidebar.error(
            f"Error probando Football-Data: {error}"
        )
# =========================================================
# SUPABASE: LEER Y GUARDAR CACHÉ
# =========================================================

def leer_cache(cache_key: str):
    """
    Busca una respuesta vigente en Supabase.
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

        vencimiento = convertir_fecha_supabase(
            registro["expires_at"]
        )

        if vencimiento <= ahora_utc():
            return None

        return registro["response_data"]

    except Exception as error:
        st.sidebar.caption(
            f"Error leyendo caché: {error}"
        )
        return None


def guardar_cache(
    cache_key: str,
    endpoint: str,
    parametros: dict,
    datos: dict,
    horas_vigencia: int
) -> bool:
    """
    Inserta o actualiza una respuesta en api_cache.
    """

    creado = ahora_utc()
    vence = creado + timedelta(hours=horas_vigencia)

    registro = {
        "cache_key": cache_key,
        "endpoint": endpoint,
        "parameters": parametros,
        "response_data": datos,
        "created_at": creado.isoformat(),
        "expires_at": vence.isoformat()
    }

    try:
        existente = (
            supabase
            .table("api_cache")
            .select("id")
            .eq("cache_key", cache_key)
            .limit(1)
            .execute()
        )

        if existente.data:
            (
                supabase
                .table("api_cache")
                .update(registro)
                .eq("cache_key", cache_key)
                .execute()
            )
        else:
            (
                supabase
                .table("api_cache")
                .insert(registro)
                .execute()
            )

        return True

    except Exception as error:
        st.sidebar.caption(
            f"Error guardando caché: {error}"
        )
        return False


# =========================================================
# ADAPTADOR DE FOOTBALL-DATA
# =========================================================

MAPA_ESTADOS_FD = {
    "FINISHED": "FT",
    "IN_PLAY": "2H",
    "PAUSED": "HT",
    "TIMED": "NS",
    "SCHEDULED": "NS",
    "POSTPONED": "PST",
    "SUSPENDED": "SUSP",
    "CANCELLED": "CANC",
    "AWARDED": "FT"
}


def adaptar_partido_football_data(partido: dict) -> dict:
    """Convierte un partido de Football-Data al formato interno de la app."""
    local = partido.get("homeTeam") or {}
    visitante = partido.get("awayTeam") or {}
    competicion = partido.get("competition") or {}
    area = partido.get("area") or {}
    marcador = partido.get("score") or {}
    full_time = marcador.get("fullTime") or {}

    return {
        "fixture": {
            "id": partido.get("id"),
            "date": partido.get("utcDate"),
            "status": {
                "short": MAPA_ESTADOS_FD.get(
                    partido.get("status"),
                    partido.get("status")
                )
            }
        },
        "league": {
            "id": competicion.get("id"),
            "name": competicion.get("name"),
            "country": area.get("name"),
            "season": (partido.get("season") or {}).get("startDate", "")[:4]
        },
        "teams": {
            "home": {
                "id": local.get("id"),
                "name": local.get("name") or local.get("shortName"),
                "logo": local.get("crest")
            },
            "away": {
                "id": visitante.get("id"),
                "name": visitante.get("name") or visitante.get("shortName"),
                "logo": visitante.get("crest")
            }
        },
        "goals": {
            "home": full_time.get("home"),
            "away": full_time.get("away")
        }
    }


def adaptar_respuesta_football_data(datos: dict) -> dict:
    partidos = datos.get("matches", [])
    return {
        "response": [
            adaptar_partido_football_data(partido)
            for partido in partidos
        ],
        "results": len(partidos),
        "errors": {}
    }


# =========================================================
# CONSULTAS A LOS DOS PROVEEDORES
# =========================================================

def consultar_api_football(
    endpoint: str,
    parametros: dict | None = None
) -> dict:
    """Consulta API-Football y devuelve su formato original."""
    if not API_FOOTBALL_KEY:
        return {
            "response": [],
            "results": 0,
            "errors": {"api_football": "No hay API key configurada."}
        }

    try:
        respuesta = requests.get(
            f"{BASE_URL}{endpoint}",
            headers=HEADERS_API,
            params=parametros or {},
            timeout=30
        )
        respuesta.raise_for_status()
        datos = respuesta.json()
    except Exception as error:
        return {
            "response": [],
            "results": 0,
            "errors": {"api_football": str(error)}
        }

    if datos.get("errors"):
        return datos

    datos.setdefault("response", [])
    datos.setdefault("results", len(datos["response"]))
    return datos


def consultar_football_data(
    endpoint: str,
    parametros: dict | None = None
) -> dict:
    respuesta = requests.get(
        f"{FOOTBALL_DATA_BASE_URL}{endpoint}",
        headers=HEADERS_FOOTBALL_DATA,
        params=parametros or {},
        timeout=30
    )

    try:
        datos = respuesta.json()
    except ValueError:
        datos = {"message": respuesta.text[:500]}

    if respuesta.status_code != 200:
        mensaje = (
            datos.get("message")
            or datos.get("error")
            or f"HTTP {respuesta.status_code}"
        )
        return {
            "response": [],
            "results": 0,
            "errors": {"football_data": mensaje}
        }

    return adaptar_respuesta_football_data(datos)


def marcar_proveedor(datos: dict, proveedor: str) -> dict:
    datos = dict(datos)
    datos["_provider"] = proveedor
    for partido in datos.get("response", []):
        partido["_provider"] = proveedor
    return datos


# =========================================================
# CONSULTAS ESPECÍFICAS CON FALLBACK
# =========================================================

def consultar_partidos_fecha(fecha_consulta: str):
    cache_key = f"multi_matches_{fecha_consulta}"
    datos_guardados = leer_cache(cache_key)

    if datos_guardados is not None:
        return datos_guardados, datos_guardados.get("_provider", "Base de datos")

    # 1. Proveedor principal: API-Football
    datos_api = consultar_api_football(
        "/fixtures",
        {
            "date": fecha_consulta,
            "timezone": "America/Bogota"
        }
    )

    if not datos_api.get("errors") and datos_api.get("response"):
        datos_api = marcar_proveedor(datos_api, "API-Football")
        guardar_cache(
            cache_key=cache_key,
            endpoint="api_football:/fixtures",
            parametros={"date": fecha_consulta, "timezone": "America/Bogota"},
            datos=datos_api,
            horas_vigencia=2
        )
        return datos_api, "API-Football"

    # 2. Respaldo: Football-Data
    datos_fd = consultar_football_data(
        "/matches",
        {
            "dateFrom": fecha_consulta,
            "dateTo": fecha_consulta
        }
    )

    if not datos_fd.get("errors") and datos_fd.get("response"):
        datos_fd = marcar_proveedor(datos_fd, "Football-Data")
        guardar_cache(
            cache_key=cache_key,
            endpoint="football_data:/matches",
            parametros={"dateFrom": fecha_consulta, "dateTo": fecha_consulta},
            datos=datos_fd,
            horas_vigencia=2
        )
        return datos_fd, "Football-Data"

    errores = {
        "API-Football": datos_api.get("errors", {}),
        "Football-Data": datos_fd.get("errors", {})
    }
    return {"response": [], "results": 0, "errors": errores}, "Sin proveedor"


def _ordenar_y_recortar_finalizados(datos: dict, cantidad: int) -> dict:
    """Filtra partidos terminados, ordena del más antiguo al más reciente
    y conserva los últimos `cantidad`.
    """
    partidos = []

    for partido in datos.get("response", []):
        fixture = partido.get("fixture", {})
        estado = fixture.get("status", {}).get("short")
        fecha = fixture.get("date") or ""

        if estado in ESTADOS_FINALIZADOS:
            partidos.append((fecha, partido))

    partidos.sort(key=lambda item: item[0])
    seleccionados = [partido for _, partido in partidos[-cantidad:]]

    resultado = dict(datos)
    resultado["response"] = seleccionados
    resultado["results"] = len(seleccionados)
    resultado["errors"] = datos.get("errors", {})
    return resultado


def consultar_ultimos_partidos(
    id_equipo: int,
    cantidad: int = 10,
    proveedor: str = "API-Football",
    id_liga: int | None = None,
    temporada: int | None = None
):
    """Obtiene partidos terminados del equipo.

    En API-Football Free evitamos `last` y consultamos la MISMA liga y
    temporada del partido seleccionado. Esto evita pedir temporadas antiguas
    no incluidas en el plan gratuito.
    """
    if proveedor == "Football-Data":
        cache_key = f"v4_football_data_team_{id_equipo}_recent_{cantidad}"
        datos_guardados = leer_cache(cache_key)
        if datos_guardados is not None:
            return datos_guardados, "Base de datos"

        datos = consultar_football_data(
            f"/teams/{id_equipo}/matches",
            {
                "status": "FINISHED",
                "dateFrom": (hoy_colombia() - timedelta(days=730)).isoformat(),
                "dateTo": hoy_colombia().isoformat()
            }
        )
        datos = _ordenar_y_recortar_finalizados(datos, cantidad)

        if datos.get("response"):
            datos = marcar_proveedor(datos, "Football-Data")
            guardar_cache(
                cache_key=cache_key,
                endpoint=f"football_data:/teams/{id_equipo}/matches",
                parametros={"status": "FINISHED"},
                datos=datos,
                horas_vigencia=12
            )
        return datos, "Football-Data"

    if not id_liga or not temporada:
        return {
            "response": [],
            "results": 0,
            "errors": {
                "analysis": "Faltan el ID de liga o la temporada del partido."
            },
            "_provider": "API-Football"
        }, "API-Football"

    cache_key = (
        f"v4_api_football_team_{id_equipo}_league_{id_liga}_"
        f"season_{temporada}_{cantidad}"
    )
    datos_guardados = leer_cache(cache_key)
    if datos_guardados is not None:
        return datos_guardados, "Base de datos"

    parametros = {
        "team": id_equipo,
        "league": id_liga,
        "season": temporada,
        "status": "FT-AET-PEN",
        "timezone": "America/Bogota"
    }

    datos = consultar_api_football("/fixtures", parametros)
    datos = _ordenar_y_recortar_finalizados(datos, cantidad)

    if datos.get("response"):
        datos = marcar_proveedor(datos, "API-Football")
        guardar_cache(
            cache_key=cache_key,
            endpoint="api_football:/fixtures",
            parametros=parametros,
            datos=datos,
            horas_vigencia=12
        )
    return datos, "API-Football"

def consultar_enfrentamientos(
    id_local: int,
    id_visitante: int,
    cantidad: int = 10,
    proveedor: str = "API-Football"
):
    """Obtiene H2H sin utilizar el parámetro `last` y recorta localmente."""
    ids_ordenados = sorted([id_local, id_visitante])

    if proveedor == "Football-Data":
        cache_key = (
            f"v3_football_data_h2h_{ids_ordenados[0]}_"
            f"{ids_ordenados[1]}_{cantidad}"
        )
        datos_guardados = leer_cache(cache_key)
        if datos_guardados is not None:
            return datos_guardados, "Base de datos"

        datos_equipo, _ = consultar_ultimos_partidos(
            id_local, 50, "Football-Data"
        )
        enfrentamientos = []
        for partido in datos_equipo.get("response", []):
            equipos = partido.get("teams", {})
            ids_partido = {
                equipos.get("home", {}).get("id"),
                equipos.get("away", {}).get("id")
            }
            if {id_local, id_visitante} == ids_partido:
                enfrentamientos.append(partido)

        datos = {
            "response": enfrentamientos[-cantidad:],
            "results": len(enfrentamientos[-cantidad:]),
            "errors": {},
            "_provider": "Football-Data"
        }
        if datos["response"]:
            guardar_cache(
                cache_key=cache_key,
                endpoint="football_data:h2h_local_filter",
                parametros={"home": id_local, "away": id_visitante},
                datos=datos,
                horas_vigencia=168
            )
        return datos, "Football-Data"

    cache_key = (
        f"v3_api_football_h2h_{ids_ordenados[0]}_"
        f"{ids_ordenados[1]}_{cantidad}"
    )
    datos_guardados = leer_cache(cache_key)
    if datos_guardados is not None:
        return datos_guardados, "Base de datos"

    parametros = {
        "h2h": f"{id_local}-{id_visitante}",
        "timezone": "America/Bogota"
    }

    datos = consultar_api_football("/fixtures", parametros)
    datos = _ordenar_y_recortar_finalizados(datos, cantidad)

    if datos.get("response"):
        datos = marcar_proveedor(datos, "API-Football")
        guardar_cache(
            cache_key=cache_key,
            endpoint="api_football:/fixtures",
            parametros=parametros,
            datos=datos,
            horas_vigencia=168
        )
    return datos, "API-Football"


# =========================================================
# CONSTRUIR TABLA DE PARTIDOS DISPONIBLES
# =========================================================

def construir_tabla_partidos(datos_api: dict) -> pd.DataFrame:
    registros = []
    proveedor_raiz = datos_api.get("_provider", "Desconocido")

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        liga = elemento.get("league", {})
        equipos = elemento.get("teams", {})

        local = equipos.get("home", {})
        visitante = equipos.get("away", {})

        registros.append({
            "ID partido": fixture.get("id"),
            "Fecha original": fixture.get("date"),
            "Fecha": formatear_fecha_partido(
                fixture.get("date")
            ),
            "País": liga.get("country"),
            "ID liga": liga.get("id"),
            "Temporada": liga.get("season"),
            "Liga": liga.get("name"),
            "Local": local.get("name"),
            "Visitante": visitante.get("name"),
            "Estado": fixture.get(
                "status", {}
            ).get("short"),
            "ID local": local.get("id"),
            "ID visitante": visitante.get("id"),
            "Logo local": local.get("logo"),
            "Logo visitante": visitante.get("logo"),
            "Proveedor": elemento.get("_provider", proveedor_raiz)
        })

    return pd.DataFrame(registros)


# =========================================================
# PROCESAR FORMA DE UN EQUIPO
# =========================================================

def analizar_equipo(
    datos_api: dict,
    id_equipo: int
):
    registros = []

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        estado = fixture.get(
            "status", {}
        ).get("short")

        if estado not in ESTADOS_FINALIZADOS:
            continue

        equipos = elemento.get("teams", {})
        goles = elemento.get("goals", {})

        goles_local = goles.get("home")
        goles_visitante = goles.get("away")

        if (
            goles_local is None
            or goles_visitante is None
        ):
            continue

        id_local = equipos.get(
            "home", {}
        ).get("id")

        es_local = id_local == id_equipo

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
            icono = "🟢"
        elif goles_favor == goles_contra:
            resultado = "E"
            icono = "🟡"
        else:
            resultado = "P"
            icono = "🔴"

        goles_totales = (
            goles_local + goles_visitante
        )

        registros.append({
            "Fecha": formatear_fecha_partido(
                fixture.get("date")
            ).split(" ")[0],
            "Liga": elemento.get(
                "league", {}
            ).get("name"),
            "Local": equipos.get(
                "home", {}
            ).get("name"),
            "Marcador": (
                f"{goles_local} - {goles_visitante}"
            ),
            "Visitante": equipos.get(
                "away", {}
            ).get("name"),
            "Condición": condicion,
            "Resultado": resultado,
            "Forma": icono,
            "Goles favor": goles_favor,
            "Goles contra": goles_contra,
            "Goles totales": goles_totales,
            "Más 1.5": int(goles_totales >= 2),
            "Más 2.5": int(goles_totales >= 3),
            "Ambos marcan": int(
                goles_local > 0
                and goles_visitante > 0
            ),
            "Marcó": int(goles_favor > 0),
            "Recibió": int(goles_contra > 0)
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    partidos = len(tabla)

    resumen = {
        "partidos": partidos,
        "victorias": int(
            (tabla["Resultado"] == "G").sum()
        ),
        "empates": int(
            (tabla["Resultado"] == "E").sum()
        ),
        "derrotas": int(
            (tabla["Resultado"] == "P").sum()
        ),
        "puntos_promedio": round(
            (
                (
                    tabla["Resultado"] == "G"
                ).sum() * 3
                +
                (
                    tabla["Resultado"] == "E"
                ).sum()
            ) / partidos,
            2
        ),
        "goles_favor_total": int(
            tabla["Goles favor"].sum()
        ),
        "goles_contra_total": int(
            tabla["Goles contra"].sum()
        ),
        "promedio_favor": round(
            tabla["Goles favor"].mean(),
            2
        ),
        "promedio_contra": round(
            tabla["Goles contra"].mean(),
            2
        ),
        "promedio_total": round(
            tabla["Goles totales"].mean(),
            2
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100,
            1
        ),
        "porcentaje_mas_25": round(
            tabla["Más 2.5"].mean() * 100,
            1
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100,
            1
        ),
        "porcentaje_marca": round(
            tabla["Marcó"].mean() * 100,
            1
        ),
        "porcentaje_recibe": round(
            tabla["Recibió"].mean() * 100,
            1
        ),
        "forma": " ".join(
            tabla["Forma"].tolist()
        )
    }

    return tabla, resumen


# =========================================================
# ANALIZAR H2H
# =========================================================

def analizar_h2h(
    datos_api: dict,
    id_local_actual: int,
    id_visitante_actual: int
):
    registros = []

    victorias_local_actual = 0
    victorias_visitante_actual = 0
    empates = 0

    for elemento in datos_api.get("response", []):
        fixture = elemento.get("fixture", {})
        estado = fixture.get(
            "status", {}
        ).get("short")

        if estado not in ESTADOS_FINALIZADOS:
            continue

        equipos = elemento.get("teams", {})
        goles = elemento.get("goals", {})

        goles_local = goles.get("home")
        goles_visitante = goles.get("away")

        if (
            goles_local is None
            or goles_visitante is None
        ):
            continue

        equipo_local_id = equipos.get(
            "home", {}
        ).get("id")

        equipo_visitante_id = equipos.get(
            "away", {}
        ).get("id")

        goles_totales = (
            goles_local + goles_visitante
        )

        ganador_id = None

        if goles_local > goles_visitante:
            ganador_id = equipo_local_id
        elif goles_visitante > goles_local:
            ganador_id = equipo_visitante_id

        if ganador_id == id_local_actual:
            victorias_local_actual += 1
        elif ganador_id == id_visitante_actual:
            victorias_visitante_actual += 1
        else:
            empates += 1

        registros.append({
            "Fecha": formatear_fecha_partido(
                fixture.get("date")
            ).split(" ")[0],
            "Local": equipos.get(
                "home", {}
            ).get("name"),
            "Marcador": (
                f"{goles_local} - {goles_visitante}"
            ),
            "Visitante": equipos.get(
                "away", {}
            ).get("name"),
            "Más 1.5": int(goles_totales >= 2),
            "Más 2.5": int(goles_totales >= 3),
            "Ambos marcan": int(
                goles_local > 0
                and goles_visitante > 0
            ),
            "Goles totales": goles_totales
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    resumen = {
        "partidos": len(tabla),
        "victorias_local": victorias_local_actual,
        "empates": empates,
        "victorias_visitante": (
            victorias_visitante_actual
        ),
        "promedio_goles": round(
            tabla["Goles totales"].mean(),
            2
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100,
            1
        ),
        "porcentaje_mas_25": round(
            tabla["Más 2.5"].mean() * 100,
            1
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100,
            1
        )
    }

    return tabla, resumen


# =========================================================
# POISSON PARA GOLES
# =========================================================

def probabilidad_poisson(
    goles_esperados: float,
    cantidad_goles: int
) -> float:
    return (
        math.exp(-goles_esperados)
        * goles_esperados ** cantidad_goles
        / math.factorial(cantidad_goles)
    )


def calcular_probabilidades_goles(
    resumen_local: dict,
    resumen_visitante: dict
):
    ataque_local = (
        resumen_local["promedio_favor"]
        + resumen_visitante["promedio_contra"]
    ) / 2

    ataque_visitante = (
        resumen_visitante["promedio_favor"]
        + resumen_local["promedio_contra"]
    ) / 2

    ataque_local = max(
        0.1,
        min(ataque_local, 4.0)
    )

    ataque_visitante = max(
        0.1,
        min(ataque_visitante, 4.0)
    )

    matriz = {}

    for goles_local in range(0, 7):
        for goles_visitante in range(0, 7):
            probabilidad = (
                probabilidad_poisson(
                    ataque_local,
                    goles_local
                )
                *
                probabilidad_poisson(
                    ataque_visitante,
                    goles_visitante
                )
            )

            matriz[
                (goles_local, goles_visitante)
            ] = probabilidad

    prob_local = sum(
        probabilidad
        for (
            goles_local,
            goles_visitante
        ), probabilidad in matriz.items()
        if goles_local > goles_visitante
    )

    prob_empate = sum(
        probabilidad
        for (
            goles_local,
            goles_visitante
        ), probabilidad in matriz.items()
        if goles_local == goles_visitante
    )

    prob_visitante = sum(
        probabilidad
        for (
            goles_local,
            goles_visitante
        ), probabilidad in matriz.items()
        if goles_visitante > goles_local
    )

    prob_mas_15 = sum(
        probabilidad
        for (
            goles_local,
            goles_visitante
        ), probabilidad in matriz.items()
        if goles_local + goles_visitante >= 2
    )

    prob_mas_25 = sum(
        probabilidad
        for (
            goles_local,
            goles_visitante
        ), probabilidad in matriz.items()
        if goles_local + goles_visitante >= 3
    )

    prob_btts = sum(
        probabilidad
        for (
            goles_local,
            goles_visitante
        ), probabilidad in matriz.items()
        if goles_local > 0
        and goles_visitante > 0
    )

    marcador_probable = max(
        matriz,
        key=matriz.get
    )

    return {
        "goles_esperados_local": round(
            ataque_local,
            2
        ),
        "goles_esperados_visitante": round(
            ataque_visitante,
            2
        ),
        "local": round(prob_local * 100, 1),
        "empate": round(prob_empate * 100, 1),
        "visitante": round(
            prob_visitante * 100,
            1
        ),
        "local_empate": round(
            (prob_local + prob_empate) * 100,
            1
        ),
        "visitante_empate": round(
            (
                prob_visitante
                + prob_empate
            ) * 100,
            1
        ),
        "mas_15": round(prob_mas_15 * 100, 1),
        "mas_25": round(prob_mas_25 * 100, 1),
        "btts": round(prob_btts * 100, 1),
        "marcador": (
            f"{marcador_probable[0]} - "
            f"{marcador_probable[1]}"
        )
    }


# =========================================================
# COMBINAR PROBABILIDADES
# =========================================================

def combinar_probabilidades(
    probabilidades_poisson: dict,
    resumen_local: dict,
    resumen_visitante: dict,
    resumen_h2h: dict | None
):
    h2h_mas_15 = (
        resumen_h2h["porcentaje_mas_15"]
        if resumen_h2h
        else 50
    )

    h2h_mas_25 = (
        resumen_h2h["porcentaje_mas_25"]
        if resumen_h2h
        else 50
    )

    h2h_btts = (
        resumen_h2h["porcentaje_btts"]
        if resumen_h2h
        else 50
    )

    mas_15 = (
        probabilidades_poisson["mas_15"] * 0.45
        + resumen_local[
            "porcentaje_mas_15"
        ] * 0.20
        + resumen_visitante[
            "porcentaje_mas_15"
        ] * 0.20
        + h2h_mas_15 * 0.15
    )

    mas_25 = (
        probabilidades_poisson["mas_25"] * 0.45
        + resumen_local[
            "porcentaje_mas_25"
        ] * 0.20
        + resumen_visitante[
            "porcentaje_mas_25"
        ] * 0.20
        + h2h_mas_25 * 0.15
    )

    btts = (
        probabilidades_poisson["btts"] * 0.45
        + resumen_local[
            "porcentaje_btts"
        ] * 0.20
        + resumen_visitante[
            "porcentaje_btts"
        ] * 0.20
        + h2h_btts * 0.15
    )

    return {
        **probabilidades_poisson,
        "mas_15": round(mas_15, 1),
        "mas_25": round(mas_25, 1),
        "btts": round(btts, 1)
    }


# =========================================================
# GENERAR TENDENCIAS
# =========================================================

def generar_tendencias(
    nombre_local: str,
    nombre_visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    resumen_h2h: dict | None
):
    tendencias = []

    if resumen_local["porcentaje_marca"] >= 70:
        tendencias.append(
            f"{nombre_local} marcó en el "
            f"{resumen_local['porcentaje_marca']}% "
            "de sus partidos recientes."
        )

    if resumen_visitante["porcentaje_marca"] >= 70:
        tendencias.append(
            f"{nombre_visitante} marcó en el "
            f"{resumen_visitante['porcentaje_marca']}% "
            "de sus partidos recientes."
        )

    if resumen_local["porcentaje_recibe"] >= 70:
        tendencias.append(
            f"{nombre_local} recibió gol en el "
            f"{resumen_local['porcentaje_recibe']}% "
            "de sus partidos recientes."
        )

    if resumen_visitante["porcentaje_recibe"] >= 70:
        tendencias.append(
            f"{nombre_visitante} recibió gol en el "
            f"{resumen_visitante['porcentaje_recibe']}% "
            "de sus partidos recientes."
        )

    promedio_mas_15 = (
        resumen_local["porcentaje_mas_15"]
        + resumen_visitante["porcentaje_mas_15"]
    ) / 2

    if promedio_mas_15 >= 70:
        tendencias.append(
            "Los antecedentes recientes de ambos equipos "
            "favorecen un partido con al menos dos goles."
        )

    promedio_mas_25 = (
        resumen_local["porcentaje_mas_25"]
        + resumen_visitante["porcentaje_mas_25"]
    ) / 2

    if promedio_mas_25 >= 65:
        tendencias.append(
            "Ambos equipos presentan una tendencia reciente "
            "favorable a más de 2.5 goles."
        )

    promedio_btts = (
        resumen_local["porcentaje_btts"]
        + resumen_visitante["porcentaje_btts"]
    ) / 2

    if promedio_btts >= 65:
        tendencias.append(
            "La frecuencia reciente favorece que ambos "
            "equipos puedan marcar."
        )

    if resumen_h2h:
        if resumen_h2h["porcentaje_mas_15"] >= 70:
            tendencias.append(
                "Los enfrentamientos directos también "
                "favorecen más de 1.5 goles."
            )

        if resumen_h2h["porcentaje_mas_25"] <= 35:
            tendencias.append(
                "Los enfrentamientos directos han sido "
                "más cerrados que la forma reciente."
            )

    if not tendencias:
        tendencias.append(
            "No se detecta una tendencia suficientemente "
            "dominante; los indicadores son mixtos."
        )

    return tendencias


# =========================================================
# RECOMENDACIÓN
# =========================================================

def generar_recomendacion(
    probabilidades: dict
):
    mercados = [
        {
            "mercado": "Más de 1.5 goles",
            "probabilidad": probabilidades["mas_15"],
            "tipo": "goles"
        },
        {
            "mercado": "Local o empate",
            "probabilidad": probabilidades[
                "local_empate"
            ],
            "tipo": "resultado"
        },
        {
            "mercado": "Visitante o empate",
            "probabilidad": probabilidades[
                "visitante_empate"
            ],
            "tipo": "resultado"
        },
        {
            "mercado": "Más de 2.5 goles",
            "probabilidad": probabilidades["mas_25"],
            "tipo": "goles"
        },
        {
            "mercado": "Ambos equipos marcan",
            "probabilidad": probabilidades["btts"],
            "tipo": "goles"
        }
    ]

    mercados_ordenados = sorted(
        mercados,
        key=lambda mercado: mercado["probabilidad"],
        reverse=True
    )

    principal = mercados_ordenados[0]
    alternativa = mercados_ordenados[1]

    probabilidad = principal["probabilidad"]

    if probabilidad >= 78:
        confianza = "Alta"
    elif probabilidad >= 68:
        confianza = "Media-alta"
    elif probabilidad >= 58:
        confianza = "Media"
    else:
        confianza = "Baja"

    return principal, alternativa, confianza


# =========================================================
# EXPLICACIÓN DEL ANÁLISIS
# =========================================================

def generar_texto_analisis(
    nombre_local: str,
    nombre_visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    probabilidades: dict,
    principal: dict,
    resumen_h2h: dict | None
):
    if (
        resumen_local["puntos_promedio"]
        >
        resumen_visitante["puntos_promedio"] + 0.4
    ):
        forma = (
            f"{nombre_local} llega con mejor forma reciente "
            f"que {nombre_visitante}."
        )

    elif (
        resumen_visitante["puntos_promedio"]
        >
        resumen_local["puntos_promedio"] + 0.4
    ):
        forma = (
            f"{nombre_visitante} presenta una forma reciente "
            f"superior a {nombre_local}."
        )

    else:
        forma = (
            "Los equipos llegan con un rendimiento reciente "
            "relativamente equilibrado."
        )

    goles = (
        f"El modelo estima "
        f"{probabilidades['goles_esperados_local']} goles "
        f"para {nombre_local} y "
        f"{probabilidades['goles_esperados_visitante']} para "
        f"{nombre_visitante}."
    )

    historial = ""

    if resumen_h2h:
        historial = (
            f" En los {resumen_h2h['partidos']} "
            "enfrentamientos directos analizados, "
            f"el promedio fue de "
            f"{resumen_h2h['promedio_goles']} goles."
        )

    conclusion = (
        f" El mercado con mayor respaldo estadístico es "
        f"**{principal['mercado']}**, con una estimación "
        f"de {principal['probabilidad']}%."
    )

    return (
        f"{forma} {goles}{historial}{conclusion}"
    )


# =========================================================
# MOSTRAR EQUIPO
# =========================================================

def mostrar_equipo(
    nombre: str,
    tabla: pd.DataFrame,
    resumen: dict
):
    st.markdown(f"### {nombre}")

    if resumen is None:
        st.warning(
            "No hay suficientes partidos finalizados."
        )
        return

    st.markdown(
        f"**Forma reciente:** {resumen['forma']}"
    )

    columna_1, columna_2, columna_3 = st.columns(3)

    columna_1.metric(
        "Victorias",
        resumen["victorias"]
    )

    columna_2.metric(
        "Empates",
        resumen["empates"]
    )

    columna_3.metric(
        "Derrotas",
        resumen["derrotas"]
    )

    columna_4, columna_5, columna_6 = st.columns(3)

    columna_4.metric(
        "Goles a favor / partido",
        resumen["promedio_favor"]
    )

    columna_5.metric(
        "Goles recibidos / partido",
        resumen["promedio_contra"]
    )

    columna_6.metric(
        "Goles totales / partido",
        resumen["promedio_total"]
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
                "Resultado"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )


# =========================================================
# SELECTOR DE FECHA
# =========================================================

hoy = hoy_colombia()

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

fecha_seleccionada = opciones_fecha[
    dia_seleccionado
]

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
    use_container_width=True
):
    try:
        with st.spinner("Consultando partidos..."):
            datos, fuente = consultar_partidos_fecha(
                fecha_seleccionada.isoformat()
            )

        if datos.get("errors"):
            st.error(
                f"Los proveedores devolvieron un error: "
                f"{datos['errors']}"
            )

        else:
            tabla_partidos = construir_tabla_partidos(
                datos
            )

            if tabla_partidos.empty:
                st.warning(
                    "No se encontraron partidos."
                )

            else:
                st.session_state["partidos"] = (
                    tabla_partidos
                )

                st.session_state["fuente_partidos"] = (
                    fuente
                )

                st.success(
                    f"Se encontraron "
                    f"{len(tabla_partidos)} partidos."
                )

                st.caption(
                    f"Fuente: {fuente}"
                )

    except Exception as error:
        st.error(
            "No fue posible consultar los partidos."
        )
        st.exception(error)


# =========================================================
# PARTIDOS DISPONIBLES
# =========================================================

if "partidos" in st.session_state:
    tabla = st.session_state["partidos"].copy()

    st.divider()
    st.subheader("Partidos disponibles")

    st.caption(
        f"Datos cargados desde: "
        f"{st.session_state.get('fuente_partidos', 'N/D')}"
    )

    columna_pais, columna_liga = st.columns(2)

    with columna_pais:
        paises = sorted(
            tabla["País"]
            .dropna()
            .unique()
            .tolist()
        )

        pais = st.selectbox(
            "Filtrar por país",
            ["Todos"] + paises
        )

    tabla_filtrada = tabla.copy()

    if pais != "Todos":
        tabla_filtrada = tabla_filtrada[
            tabla_filtrada["País"] == pais
        ]

    with columna_liga:
        ligas = sorted(
            tabla_filtrada["Liga"]
            .dropna()
            .unique()
            .tolist()
        )

        liga = st.selectbox(
            "Filtrar por liga",
            ["Todas"] + ligas
        )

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
                busqueda,
                case=False,
                na=False
            )
            |
            tabla_filtrada["Visitante"].str.contains(
                busqueda,
                case=False,
                na=False
            )
        )

        tabla_filtrada = tabla_filtrada[filtro]

    if tabla_filtrada.empty:
        st.warning(
            "No hay partidos con esos filtros."
        )

    else:
        st.dataframe(
            tabla_filtrada[
                [
                    "Fecha",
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

        opciones = []

        for indice, fila in tabla_filtrada.iterrows():
            opciones.append(
                f"{indice} | {fila['Liga']} | "
                f"{fila['Local']} vs "
                f"{fila['Visitante']}"
            )

        seleccion = st.selectbox(
            "Selecciona el partido",
            opciones
        )

        indice = int(
            seleccion.split("|")[0].strip()
        )

        partido = tabla_filtrada.iloc[indice]

        st.divider()
        st.subheader("Partido seleccionado")

        local, centro, visitante = st.columns(
            [4, 1, 4]
        )

        with local:
            if partido.get("Logo local"):
                st.image(
                    partido["Logo local"],
                    width=80
                )

            st.metric(
                "Equipo local",
                partido["Local"]
            )

        with centro:
            st.markdown("## VS")

        with visitante:
            if partido.get("Logo visitante"):
                st.image(
                    partido["Logo visitante"],
                    width=80
                )

            st.metric(
                "Equipo visitante",
                partido["Visitante"]
            )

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

                estado.write(
                    "Buscando historial del equipo local..."
                )
                progreso.progress(15)

                datos_local, fuente_local = (
                    consultar_ultimos_partidos(
                        int(partido["ID local"]),
                        10,
                        partido.get("Proveedor", "API-Football"),
                        int(partido["ID liga"]) if pd.notna(partido.get("ID liga")) else None,
                        int(partido["Temporada"]) if pd.notna(partido.get("Temporada")) else None
                    )
                )

                estado.write(
                    "Buscando historial del visitante..."
                )
                progreso.progress(35)

                datos_visitante, fuente_visitante = (
                    consultar_ultimos_partidos(
                        int(partido["ID visitante"]),
                        10,
                        partido.get("Proveedor", "API-Football"),
                        int(partido["ID liga"]) if pd.notna(partido.get("ID liga")) else None,
                        int(partido["Temporada"]) if pd.notna(partido.get("Temporada")) else None
                    )
                )

                estado.write(
                    "Buscando enfrentamientos directos..."
                )
                progreso.progress(55)

                datos_h2h, fuente_h2h = (
                    consultar_enfrentamientos(
                        int(partido["ID local"]),
                        int(partido["ID visitante"]),
                        10,
                        partido.get("Proveedor", "API-Football")
                    )
                )

                # 👇 NUEVO: bloque de debug
                if modo_debug:
                    with st.expander("🔎 DEBUG: respuesta cruda del proveedor", expanded=True):
                        st.write("**Local** — results:", datos_local.get("results"))
                        st.json(datos_local)
                        st.write("**Visitante** — results:", datos_visitante.get("results"))
                        st.json(datos_visitante)
                        st.write("**H2H** — results:", datos_h2h.get("results"))
                        st.json(datos_h2h)

                estado.write(
                    "Calculando estadísticas..."
                )
                progreso.progress(70)

                tabla_local, resumen_local = (
                    analizar_equipo(
                        datos_local,
                        int(partido["ID local"])
                    )
                )

                tabla_visitante, resumen_visitante = (
                    analizar_equipo(
                        datos_visitante,
                        int(partido["ID visitante"])
                    )
                )

                tabla_h2h, resumen_h2h = analizar_h2h(
                    datos_h2h,
                    int(partido["ID local"]),
                    int(partido["ID visitante"])
                )

                if resumen_local is None or resumen_visitante is None:
                    st.error(
                        "No fue posible construir la forma reciente de uno o ambos equipos."
                    )
                    st.write(
                        f"Liga ID: {partido.get('ID liga')} | "
                        f"Temporada: {partido.get('Temporada')} | "
                        f"Proveedor: {partido.get('Proveedor')}"
                    )
                    if resumen_local is None:
                        st.write(f"**{partido['Local']}**")
                        st.json(datos_local)
                    if resumen_visitante is None:
                        st.write(f"**{partido['Visitante']}**")
                        st.json(datos_visitante)
                    st.stop()

                estado.write(
                    "Calculando probabilidades..."
                )
                progreso.progress(82)

                probabilidades_poisson = (
                    calcular_probabilidades_goles(
                        resumen_local,
                        resumen_visitante
                    )
                )

                probabilidades = combinar_probabilidades(
                    probabilidades_poisson,
                    resumen_local,
                    resumen_visitante,
                    resumen_h2h
                )

                tendencias = generar_tendencias(
                    partido["Local"],
                    partido["Visitante"],
                    resumen_local,
                    resumen_visitante,
                    resumen_h2h
                )

                principal, alternativa, confianza = (
                    generar_recomendacion(
                        probabilidades
                    )
                )

                texto_analisis = generar_texto_analisis(
                    partido["Local"],
                    partido["Visitante"],
                    resumen_local,
                    resumen_visitante,
                    probabilidades,
                    principal,
                    resumen_h2h
                )

                estado.write(
                    "Preparando recomendación..."
                )
                progreso.progress(95)

                st.session_state["analisis"] = {
                    "id_partido": int(
                        partido["ID partido"]
                    ),
                    "partido": partido.to_dict(),
                    "tabla_local": tabla_local,
                    "tabla_visitante": tabla_visitante,
                    "tabla_h2h": tabla_h2h,
                    "resumen_local": resumen_local,
                    "resumen_visitante": (
                        resumen_visitante
                    ),
                    "resumen_h2h": resumen_h2h,
                    "probabilidades": probabilidades,
                    "tendencias": tendencias,
                    "principal": principal,
                    "alternativa": alternativa,
                    "confianza": confianza,
                    "texto_analisis": texto_analisis,
                    "fuentes": {
                        "local": fuente_local,
                        "visitante": fuente_visitante,
                        "h2h": fuente_h2h
                    }
                }

                progreso.progress(100)
                estado.success(
                    "Análisis completado."
                )

            except requests.exceptions.Timeout:
                st.error(
                    "La API tardó demasiado en responder."
                )

            except Exception as error:
                st.error(
                    "Ocurrió un error generando el análisis."
                )
                st.exception(error)


# =========================================================
# MOSTRAR ANÁLISIS
# =========================================================

if "analisis" in st.session_state:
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

    pestaña_local, pestaña_visitante, pestaña_h2h = (
        st.tabs(
            [
                partido["Local"],
                partido["Visitante"],
                "Enfrentamientos directos"
            ]
        )
    )

    with pestaña_local:
        mostrar_equipo(
            partido["Local"],
            analisis["tabla_local"],
            analisis["resumen_local"]
        )

    with pestaña_visitante:
        mostrar_equipo(
            partido["Visitante"],
            analisis["tabla_visitante"],
            analisis["resumen_visitante"]
        )

    with pestaña_h2h:
        resumen_h2h = analisis["resumen_h2h"]

        if resumen_h2h is None:
            st.warning(
                "No hay enfrentamientos directos disponibles."
            )

        else:
            columna_1, columna_2, columna_3 = (
                st.columns(3)
            )

            columna_1.metric(
                f"Victorias {partido['Local']}",
                resumen_h2h["victorias_local"]
            )

            columna_2.metric(
                "Empates",
                resumen_h2h["empates"]
            )

            columna_3.metric(
                f"Victorias {partido['Visitante']}",
                resumen_h2h[
                    "victorias_visitante"
                ]
            )

            st.dataframe(
                analisis["tabla_h2h"][
                    [
                        "Fecha",
                        "Local",
                        "Marcador",
                        "Visitante"
                    ]
                ],
                use_container_width=True,
                hide_index=True
            )

    st.divider()
    st.subheader("📈 Probabilidades estimadas")

    probabilidades = analisis["probabilidades"]

    columna_1, columna_2, columna_3 = st.columns(3)

    columna_1.metric(
        "Gana local",
        f"{probabilidades['local']}%"
    )

    columna_2.metric(
        "Empate",
        f"{probabilidades['empate']}%"
    )

    columna_3.metric(
        "Gana visitante",
        f"{probabilidades['visitante']}%"
    )

    columna_4, columna_5, columna_6 = st.columns(3)

    columna_4.metric(
        "Más de 1.5 goles",
        f"{probabilidades['mas_15']}%"
    )

    columna_5.metric(
        "Más de 2.5 goles",
        f"{probabilidades['mas_25']}%"
    )

    columna_6.metric(
        "Ambos marcan",
        f"{probabilidades['btts']}%"
    )

    st.write(
        f"**Marcador estadístico más probable:** "
        f"{probabilidades['marcador']}"
    )

    st.write(
        f"**Goles esperados:** "
        f"{partido['Local']} "
        f"{probabilidades['goles_esperados_local']} — "
        f"{probabilidades['goles_esperados_visitante']} "
        f"{partido['Visitante']}"
    )

    st.divider()
    st.subheader("🔥 Tendencias detectadas")

    for tendencia in analisis["tendencias"]:
        st.write(f"• {tendencia}")

    st.divider()
    st.subheader("🤖 Análisis inteligente")

    st.info(
        analisis["texto_analisis"]
    )

    principal = analisis["principal"]
    alternativa = analisis["alternativa"]

    st.subheader("🎯 Recomendación principal")

    st.success(
        f"**{principal['mercado']}**\n\n"
        f"Probabilidad estimada: "
        f"**{principal['probabilidad']}%**\n\n"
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
