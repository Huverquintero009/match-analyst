from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import math

import pandas as pd
import requests
import streamlit as st
from supabase import Client, create_client


# =========================================================
# CONFIGURACIÓN
# =========================================================

st.set_page_config(
    page_title="Match Analyst",
    page_icon="⚽",
    layout="wide",
)

st.title("⚽ Match Analyst — Beta")
st.caption(
    "Muestra y analiza únicamente los partidos para los que "
    "los proveedores actuales entregan información suficiente."
)

ZONA_COLOMBIA = ZoneInfo("America/Bogota")
API_FOOTBALL_URL = "https://v3.football.api-sports.io"
FOOTBALL_DATA_URL = "https://api.football-data.org/v4"

ESTADOS_FINALIZADOS = {"FT", "AET", "PEN"}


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


HEADERS_API_FOOTBALL = {
    "x-apisports-key": API_FOOTBALL_KEY
}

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
    st.error("No fue posible iniciar Supabase.")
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
    st.sidebar.error("❌ Supabase no disponible")


# =========================================================
# UTILIDADES
# =========================================================

def fecha_colombia() -> datetime.date:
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


def normalizar_estado_fd(estado: str | None) -> str:
    mapa = {
        "FINISHED": "FT",
        "IN_PLAY": "2H",
        "PAUSED": "HT",
        "TIMED": "NS",
        "SCHEDULED": "NS",
        "POSTPONED": "PST",
        "SUSPENDED": "SUSP",
        "CANCELLED": "CANC",
        "AWARDED": "FT",
    }
    return mapa.get(estado or "", estado or "N/D")


def respuesta_json_segura(respuesta: requests.Response) -> dict:
    try:
        return respuesta.json()
    except ValueError:
        return {
            "message": respuesta.text[:500],
        }


# =========================================================
# FOOTBALL-DATA: PROVEEDOR ANALIZABLE
# =========================================================

def consultar_football_data(
    endpoint: str,
    parametros: dict | None = None,
) -> dict:
    respuesta = requests.get(
        f"{FOOTBALL_DATA_URL}{endpoint}",
        headers=HEADERS_FOOTBALL_DATA,
        params=parametros or {},
        timeout=30,
    )

    datos = respuesta_json_segura(respuesta)

    if respuesta.status_code != 200:
        return {
            "ok": False,
            "error": (
                datos.get("message")
                or datos.get("error")
                or f"HTTP {respuesta.status_code}"
            ),
            "matches": [],
        }

    return {
        "ok": True,
        "error": None,
        "matches": datos.get("matches", []),
    }


def partidos_fecha_football_data(
    fecha_consulta: str,
) -> tuple[list[dict], str]:
    cache_key = f"fd_matches_v3_{fecha_consulta}"
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado.get("matches", []), "Base de datos"

    resultado = consultar_football_data(
        "/matches",
        {
            "dateFrom": fecha_consulta,
            "dateTo": fecha_consulta,
        },
    )

    if not resultado["ok"]:
        return [], f"Football-Data: {resultado['error']}"

    guardar_cache(
        cache_key=cache_key,
        endpoint="football-data:/matches",
        parametros={
            "dateFrom": fecha_consulta,
            "dateTo": fecha_consulta,
        },
        datos={"matches": resultado["matches"]},
        horas_vigencia=2,
    )

    return resultado["matches"], "Football-Data"


def historial_equipo_football_data(
    equipo_id: int,
    cantidad: int = 10,
) -> tuple[list[dict], str]:
    cache_key = f"fd_team_v3_{equipo_id}_{cantidad}"
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado.get("matches", []), "Base de datos"

    resultado = consultar_football_data(
        f"/teams/{equipo_id}/matches",
        {
            "status": "FINISHED",
            "limit": cantidad,
        },
    )

    if not resultado["ok"]:
        return [], f"Football-Data: {resultado['error']}"

    partidos = resultado["matches"][-cantidad:]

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


def h2h_football_data(
    local_id: int,
    visitante_id: int,
    cantidad: int = 10,
) -> tuple[list[dict], str]:
    ids = sorted([local_id, visitante_id])
    cache_key = f"fd_h2h_v3_{ids[0]}_{ids[1]}_{cantidad}"
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado.get("matches", []), "Base de datos"

    # Football-Data no ofrece H2H directo en el plan usado.
    # Consultamos más historial del local y filtramos encuentros.
    resultado = consultar_football_data(
        f"/teams/{local_id}/matches",
        {
            "status": "FINISHED",
            "limit": 100,
        },
    )

    if not resultado["ok"]:
        return [], f"Football-Data: {resultado['error']}"

    enfrentamientos = []

    for partido in resultado["matches"]:
        home_id = (partido.get("homeTeam") or {}).get("id")
        away_id = (partido.get("awayTeam") or {}).get("id")

        if {home_id, away_id} == {local_id, visitante_id}:
            enfrentamientos.append(partido)

    enfrentamientos = enfrentamientos[-cantidad:]

    if enfrentamientos:
        guardar_cache(
            cache_key=cache_key,
            endpoint="football-data:h2h-filter",
            parametros={
                "local_id": local_id,
                "visitante_id": visitante_id,
                "cantidad": cantidad,
            },
            datos={"matches": enfrentamientos},
            horas_vigencia=168,
        )

    return enfrentamientos, "Football-Data"


# =========================================================
# API-FOOTBALL: SOLO PARA MOSTRAR PARTIDOS SIN ANÁLISIS
# =========================================================

def partidos_fecha_api_football(
    fecha_consulta: str,
) -> tuple[list[dict], str]:
    if not API_FOOTBALL_KEY:
        return [], "API-Football sin llave"

    cache_key = f"af_schedule_v3_{fecha_consulta}"
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado.get("response", []), "Base de datos"

    try:
        respuesta = requests.get(
            f"{API_FOOTBALL_URL}/fixtures",
            headers=HEADERS_API_FOOTBALL,
            params={
                "date": fecha_consulta,
                "timezone": "America/Bogota",
            },
            timeout=30,
        )
        datos = respuesta_json_segura(respuesta)
    except Exception as error:
        return [], f"API-Football: {error}"

    if respuesta.status_code != 200 or datos.get("errors"):
        return [], f"API-Football: {datos.get('errors', respuesta.status_code)}"

    partidos = datos.get("response", [])

    if partidos:
        guardar_cache(
            cache_key=cache_key,
            endpoint="api-football:/fixtures",
            parametros={
                "date": fecha_consulta,
                "timezone": "America/Bogota",
            },
            datos={"response": partidos},
            horas_vigencia=2,
        )

    return partidos, "API-Football"


# =========================================================
# NORMALIZACIÓN DE PARTIDOS
# =========================================================

def normalizar_partido_fd(partido: dict) -> dict:
    local = partido.get("homeTeam") or {}
    visitante = partido.get("awayTeam") or {}
    competicion = partido.get("competition") or {}
    area = partido.get("area") or {}

    return {
        "ID partido": partido.get("id"),
        "Fecha original": partido.get("utcDate"),
        "Fecha": formatear_fecha(partido.get("utcDate")),
        "País": area.get("name") or "N/D",
        "Liga": competicion.get("name") or "N/D",
        "Local": local.get("name") or local.get("shortName"),
        "Visitante": visitante.get("name") or visitante.get("shortName"),
        "Estado": normalizar_estado_fd(partido.get("status")),
        "ID local": local.get("id"),
        "ID visitante": visitante.get("id"),
        "Logo local": local.get("crest"),
        "Logo visitante": visitante.get("crest"),
        "Proveedor": "Football-Data",
        "Análisis": "Disponible",
    }


def normalizar_partido_af(elemento: dict) -> dict:
    fixture = elemento.get("fixture") or {}
    liga = elemento.get("league") or {}
    equipos = elemento.get("teams") or {}
    local = equipos.get("home") or {}
    visitante = equipos.get("away") or {}

    return {
        "ID partido": fixture.get("id"),
        "Fecha original": fixture.get("date"),
        "Fecha": formatear_fecha(fixture.get("date")),
        "País": liga.get("country") or "N/D",
        "Liga": liga.get("name") or "N/D",
        "Local": local.get("name"),
        "Visitante": visitante.get("name"),
        "Estado": (fixture.get("status") or {}).get("short"),
        "ID local": local.get("id"),
        "ID visitante": visitante.get("id"),
        "Logo local": local.get("logo"),
        "Logo visitante": visitante.get("logo"),
        "Proveedor": "API-Football",
        "Análisis": "No disponible en plan actual",
    }


def combinar_partidos(
    partidos_fd: list[dict],
    partidos_af: list[dict],
) -> pd.DataFrame:
    registros = [
        normalizar_partido_fd(partido)
        for partido in partidos_fd
    ]

    claves_existentes = {
        (
            str(registro["Local"]).lower(),
            str(registro["Visitante"]).lower(),
        )
        for registro in registros
    }

    for elemento in partidos_af:
        registro = normalizar_partido_af(elemento)
        clave = (
            str(registro["Local"]).lower(),
            str(registro["Visitante"]).lower(),
        )

        if clave not in claves_existentes:
            registros.append(registro)

    return pd.DataFrame(registros)


# =========================================================
# ANÁLISIS ESTADÍSTICO
# =========================================================

def procesar_historial_fd(
    partidos: list[dict],
    equipo_id: int,
) -> tuple[pd.DataFrame, dict | None]:
    registros = []

    for partido in partidos:
        if normalizar_estado_fd(partido.get("status")) not in ESTADOS_FINALIZADOS:
            continue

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

        goles_totales = goles_local + goles_visitante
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
            "Goles totales": goles_totales,
            "Más 1.5": int(goles_totales >= 2),
            "Más 2.5": int(goles_totales >= 3),
            "Ambos marcan": int(
                goles_local > 0 and goles_visitante > 0
            ),
            "Marcó": int(goles_favor > 0),
            "Recibió": int(goles_contra > 0),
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
        "promedio_total": round(
            tabla["Goles totales"].mean(),
            2,
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100,
            1,
        ),
        "porcentaje_mas_25": round(
            tabla["Más 2.5"].mean() * 100,
            1,
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100,
            1,
        ),
        "porcentaje_marca": round(
            tabla["Marcó"].mean() * 100,
            1,
        ),
        "porcentaje_recibe": round(
            tabla["Recibió"].mean() * 100,
            1,
        ),
        "forma": " ".join(tabla["Forma"].tolist()),
    }

    return tabla, resumen


def procesar_h2h_fd(
    partidos: list[dict],
    local_actual_id: int,
    visitante_actual_id: int,
) -> tuple[pd.DataFrame, dict | None]:
    registros = []
    victorias_local = 0
    victorias_visitante = 0
    empates = 0

    for partido in partidos:
        local = partido.get("homeTeam") or {}
        visitante = partido.get("awayTeam") or {}
        score = partido.get("score") or {}
        full_time = score.get("fullTime") or {}

        goles_local = full_time.get("home")
        goles_visitante = full_time.get("away")

        if goles_local is None or goles_visitante is None:
            continue

        ganador = None
        if goles_local > goles_visitante:
            ganador = local.get("id")
        elif goles_visitante > goles_local:
            ganador = visitante.get("id")

        if ganador == local_actual_id:
            victorias_local += 1
        elif ganador == visitante_actual_id:
            victorias_visitante += 1
        else:
            empates += 1

        total = goles_local + goles_visitante

        registros.append({
            "Fecha": formatear_fecha(
                partido.get("utcDate")
            ).split(" ")[0],
            "Local": local.get("name"),
            "Marcador": f"{goles_local} - {goles_visitante}",
            "Visitante": visitante.get("name"),
            "Goles totales": total,
            "Más 1.5": int(total >= 2),
            "Más 2.5": int(total >= 3),
            "Ambos marcan": int(
                goles_local > 0 and goles_visitante > 0
            ),
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    resumen = {
        "partidos": len(tabla),
        "victorias_local": victorias_local,
        "empates": empates,
        "victorias_visitante": victorias_visitante,
        "promedio_goles": round(
            tabla["Goles totales"].mean(),
            2,
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100,
            1,
        ),
        "porcentaje_mas_25": round(
            tabla["Más 2.5"].mean() * 100,
            1,
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100,
            1,
        ),
    }

    return tabla, resumen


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
    goles_local = (
        resumen_local["promedio_favor"]
        + resumen_visitante["promedio_contra"]
    ) / 2

    goles_visitante = (
        resumen_visitante["promedio_favor"]
        + resumen_local["promedio_contra"]
    ) / 2

    goles_local = max(0.1, min(goles_local, 4.0))
    goles_visitante = max(0.1, min(goles_visitante, 4.0))

    matriz = {}

    for gl in range(7):
        for gv in range(7):
            matriz[(gl, gv)] = (
                poisson(goles_local, gl)
                * poisson(goles_visitante, gv)
            )

    p_local = sum(
        p for (gl, gv), p in matriz.items()
        if gl > gv
    )
    p_empate = sum(
        p for (gl, gv), p in matriz.items()
        if gl == gv
    )
    p_visitante = sum(
        p for (gl, gv), p in matriz.items()
        if gv > gl
    )
    p_mas_15 = sum(
        p for (gl, gv), p in matriz.items()
        if gl + gv >= 2
    )
    p_mas_25 = sum(
        p for (gl, gv), p in matriz.items()
        if gl + gv >= 3
    )
    p_btts = sum(
        p for (gl, gv), p in matriz.items()
        if gl > 0 and gv > 0
    )

    marcador = max(matriz, key=matriz.get)

    return {
        "local": round(p_local * 100, 1),
        "empate": round(p_empate * 100, 1),
        "visitante": round(p_visitante * 100, 1),
        "local_empate": round(
            (p_local + p_empate) * 100,
            1,
        ),
        "visitante_empate": round(
            (p_visitante + p_empate) * 100,
            1,
        ),
        "mas_15": round(p_mas_15 * 100, 1),
        "mas_25": round(p_mas_25 * 100, 1),
        "btts": round(p_btts * 100, 1),
        "goles_esperados_local": round(goles_local, 2),
        "goles_esperados_visitante": round(
            goles_visitante,
            2,
        ),
        "marcador": f"{marcador[0]} - {marcador[1]}",
    }


def combinar_tendencias(
    probabilidades: dict,
    resumen_local: dict,
    resumen_visitante: dict,
    resumen_h2h: dict | None,
) -> dict:
    h2h_mas_15 = (
        resumen_h2h["porcentaje_mas_15"]
        if resumen_h2h else 50
    )
    h2h_mas_25 = (
        resumen_h2h["porcentaje_mas_25"]
        if resumen_h2h else 50
    )
    h2h_btts = (
        resumen_h2h["porcentaje_btts"]
        if resumen_h2h else 50
    )

    probabilidades = dict(probabilidades)

    probabilidades["mas_15"] = round(
        probabilidades["mas_15"] * 0.45
        + resumen_local["porcentaje_mas_15"] * 0.20
        + resumen_visitante["porcentaje_mas_15"] * 0.20
        + h2h_mas_15 * 0.15,
        1,
    )

    probabilidades["mas_25"] = round(
        probabilidades["mas_25"] * 0.45
        + resumen_local["porcentaje_mas_25"] * 0.20
        + resumen_visitante["porcentaje_mas_25"] * 0.20
        + h2h_mas_25 * 0.15,
        1,
    )

    probabilidades["btts"] = round(
        probabilidades["btts"] * 0.45
        + resumen_local["porcentaje_btts"] * 0.20
        + resumen_visitante["porcentaje_btts"] * 0.20
        + h2h_btts * 0.15,
        1,
    )

    return probabilidades


def generar_recomendacion(
    probabilidades: dict,
) -> tuple[dict, dict, str]:
    mercados = [
        {
            "mercado": "Más de 1.5 goles",
            "probabilidad": probabilidades["mas_15"],
        },
        {
            "mercado": "Local o empate",
            "probabilidad": probabilidades["local_empate"],
        },
        {
            "mercado": "Visitante o empate",
            "probabilidad": probabilidades["visitante_empate"],
        },
        {
            "mercado": "Más de 2.5 goles",
            "probabilidad": probabilidades["mas_25"],
        },
        {
            "mercado": "Ambos equipos marcan",
            "probabilidad": probabilidades["btts"],
        },
    ]

    mercados.sort(
        key=lambda mercado: mercado["probabilidad"],
        reverse=True,
    )

    principal = mercados[0]
    alternativa = mercados[1]

    if principal["probabilidad"] >= 78:
        confianza = "Alta"
    elif principal["probabilidad"] >= 68:
        confianza = "Media-alta"
    elif principal["probabilidad"] >= 58:
        confianza = "Media"
    else:
        confianza = "Baja"

    return principal, alternativa, confianza


def generar_tendencias(
    local: str,
    visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    resumen_h2h: dict | None,
) -> list[str]:
    tendencias = []

    if resumen_local["porcentaje_marca"] >= 70:
        tendencias.append(
            f"{local} marcó en el "
            f"{resumen_local['porcentaje_marca']}% "
            "de sus partidos recientes."
        )

    if resumen_visitante["porcentaje_marca"] >= 70:
        tendencias.append(
            f"{visitante} marcó en el "
            f"{resumen_visitante['porcentaje_marca']}% "
            "de sus partidos recientes."
        )

    if resumen_local["porcentaje_recibe"] >= 70:
        tendencias.append(
            f"{local} recibió gol en el "
            f"{resumen_local['porcentaje_recibe']}% "
            "de sus partidos recientes."
        )

    if resumen_visitante["porcentaje_recibe"] >= 70:
        tendencias.append(
            f"{visitante} recibió gol en el "
            f"{resumen_visitante['porcentaje_recibe']}% "
            "de sus partidos recientes."
        )

    if resumen_h2h and resumen_h2h["porcentaje_mas_15"] >= 70:
        tendencias.append(
            "Los enfrentamientos directos favorecen "
            "más de 1.5 goles."
        )

    if not tendencias:
        tendencias.append(
            "Los indicadores disponibles son mixtos; "
            "no existe una tendencia dominante."
        )

    return tendencias


def generar_texto(
    local: str,
    visitante: str,
    resumen_local: dict,
    resumen_visitante: dict,
    probabilidades: dict,
    principal: dict,
    resumen_h2h: dict | None,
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
        forma = (
            "Ambos equipos presentan una forma reciente "
            "relativamente equilibrada."
        )

    h2h = ""
    if resumen_h2h:
        h2h = (
            f" En {resumen_h2h['partidos']} enfrentamientos "
            f"directos, el promedio fue de "
            f"{resumen_h2h['promedio_goles']} goles."
        )

    return (
        f"{forma} El modelo estima "
        f"{probabilidades['goles_esperados_local']} goles para "
        f"{local} y "
        f"{probabilidades['goles_esperados_visitante']} para "
        f"{visitante}.{h2h} El mercado con mayor respaldo es "
        f"**{principal['mercado']}**, con una probabilidad "
        f"estimada de {principal['probabilidad']}%."
    )


def mostrar_equipo(
    nombre: str,
    tabla: pd.DataFrame,
    resumen: dict,
) -> None:
    st.markdown(f"### {nombre}")
    st.markdown(f"**Forma reciente:** {resumen['forma']}")

    c1, c2, c3 = st.columns(3)
    c1.metric("Victorias", resumen["victorias"])
    c2.metric("Empates", resumen["empates"])
    c3.metric("Derrotas", resumen["derrotas"])

    c4, c5, c6 = st.columns(3)
    c4.metric(
        "Goles a favor / partido",
        resumen["promedio_favor"],
    )
    c5.metric(
        "Goles recibidos / partido",
        resumen["promedio_contra"],
    )
    c6.metric(
        "Goles totales / partido",
        resumen["promedio_total"],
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
# INTERFAZ: FECHA Y PARTIDOS
# =========================================================

hoy = fecha_colombia()

opciones_fecha = {
    "Hoy": hoy,
    "Mañana": hoy + timedelta(days=1),
    "Pasado mañana": hoy + timedelta(days=2),
}

dia = st.radio(
    "Selecciona el día",
    list(opciones_fecha.keys()),
    horizontal=True,
)

fecha_seleccionada = opciones_fecha[dia]

st.write(
    f"**Fecha seleccionada:** "
    f"{fecha_seleccionada.strftime('%d/%m/%Y')}"
)

mostrar_solo_analizables = st.checkbox(
    "Mostrar solo partidos con análisis disponible",
    value=True,
)

if st.button(
    "Buscar partidos",
    type="primary",
    use_container_width=True,
):
    with st.spinner("Consultando partidos disponibles..."):
        partidos_fd, fuente_fd = partidos_fecha_football_data(
            fecha_seleccionada.isoformat()
        )

        partidos_af = []
        fuente_af = "No consultado"

        if not mostrar_solo_analizables:
            partidos_af, fuente_af = partidos_fecha_api_football(
                fecha_seleccionada.isoformat()
            )

        tabla = combinar_partidos(
            partidos_fd,
            partidos_af,
        )

    if tabla.empty:
        st.warning(
            "No hay partidos analizables disponibles para "
            "esta fecha con los planes actuales."
        )
        st.caption(
            f"Football-Data: {fuente_fd}"
        )
    else:
        st.session_state["partidos"] = tabla
        st.session_state["fuentes_fecha"] = (
            f"Football-Data: {fuente_fd} | "
            f"API-Football: {fuente_af}"
        )

        st.success(
            f"Se encontraron {len(tabla)} partidos."
        )


if "partidos" in st.session_state:
    tabla = st.session_state["partidos"].copy()

    st.divider()
    st.subheader("Partidos disponibles")
    st.caption(
        st.session_state.get("fuentes_fecha", "")
    )

    c1, c2 = st.columns(2)

    with c1:
        paises = sorted(
            tabla["País"].dropna().unique().tolist()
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
            filtrada["Liga"].dropna().unique().tolist()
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
            "No hay partidos con los filtros seleccionados."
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
                    "Análisis",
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

        indice = int(seleccion.split("|")[0].strip())
        partido = filtrada.iloc[indice]

        st.divider()
        st.subheader("Partido seleccionado")

        col_local, col_vs, col_visitante = st.columns(
            [4, 1, 4]
        )

        with col_local:
            if partido.get("Logo local"):
                st.image(
                    partido["Logo local"],
                    width=80,
                )
            st.metric(
                "Equipo local",
                partido["Local"],
            )

        with col_vs:
            st.markdown("## VS")

        with col_visitante:
            if partido.get("Logo visitante"):
                st.image(
                    partido["Logo visitante"],
                    width=80,
                )
            st.metric(
                "Equipo visitante",
                partido["Visitante"],
            )

        st.write(f"**Fecha:** {partido['Fecha']}")
        st.write(f"**Liga:** {partido['Liga']}")
        st.write(f"**País:** {partido['País']}")
        st.write(f"**Proveedor:** {partido['Proveedor']}")

        if partido["Análisis"] != "Disponible":
            st.info(
                "Este partido puede mostrarse, pero el plan "
                "actual no ofrece historial suficiente para "
                "generar un análisis responsable."
            )
        else:
            if st.button(
                "Analizar partido",
                type="primary",
                use_container_width=True,
            ):
                progreso = st.progress(0)
                mensaje = st.empty()

                mensaje.write(
                    "Consultando historial del local..."
                )
                progreso.progress(20)

                partidos_local, fuente_local = (
                    historial_equipo_football_data(
                        int(partido["ID local"]),
                        10,
                    )
                )

                mensaje.write(
                    "Consultando historial del visitante..."
                )
                progreso.progress(45)

                partidos_visitante, fuente_visitante = (
                    historial_equipo_football_data(
                        int(partido["ID visitante"]),
                        10,
                    )
                )

                mensaje.write(
                    "Buscando enfrentamientos directos..."
                )
                progreso.progress(65)

                partidos_h2h, fuente_h2h = h2h_football_data(
                    int(partido["ID local"]),
                    int(partido["ID visitante"]),
                    10,
                )

                tabla_local, resumen_local = procesar_historial_fd(
                    partidos_local,
                    int(partido["ID local"]),
                )

                tabla_visitante, resumen_visitante = (
                    procesar_historial_fd(
                        partidos_visitante,
                        int(partido["ID visitante"]),
                    )
                )

                tabla_h2h, resumen_h2h = procesar_h2h_fd(
                    partidos_h2h,
                    int(partido["ID local"]),
                    int(partido["ID visitante"]),
                )

                if resumen_local is None or resumen_visitante is None:
                    progreso.empty()
                    mensaje.empty()

                    st.warning(
                        "Este partido aparece en el calendario, "
                        "pero Football-Data no entregó suficientes "
                        "resultados finalizados para ambos equipos. "
                        "Prueba otro partido."
                    )
                else:
                    mensaje.write(
                        "Calculando probabilidades..."
                    )
                    progreso.progress(82)

                    probabilidades = calcular_probabilidades(
                        resumen_local,
                        resumen_visitante,
                    )

                    probabilidades = combinar_tendencias(
                        probabilidades,
                        resumen_local,
                        resumen_visitante,
                        resumen_h2h,
                    )

                    principal, alternativa, confianza = (
                        generar_recomendacion(
                            probabilidades
                        )
                    )

                    tendencias = generar_tendencias(
                        partido["Local"],
                        partido["Visitante"],
                        resumen_local,
                        resumen_visitante,
                        resumen_h2h,
                    )

                    texto = generar_texto(
                        partido["Local"],
                        partido["Visitante"],
                        resumen_local,
                        resumen_visitante,
                        probabilidades,
                        principal,
                        resumen_h2h,
                    )

                    st.session_state["analisis"] = {
                        "partido": partido.to_dict(),
                        "tabla_local": tabla_local,
                        "tabla_visitante": tabla_visitante,
                        "tabla_h2h": tabla_h2h,
                        "resumen_local": resumen_local,
                        "resumen_visitante": resumen_visitante,
                        "resumen_h2h": resumen_h2h,
                        "probabilidades": probabilidades,
                        "principal": principal,
                        "alternativa": alternativa,
                        "confianza": confianza,
                        "tendencias": tendencias,
                        "texto": texto,
                        "fuentes": {
                            "local": fuente_local,
                            "visitante": fuente_visitante,
                            "h2h": fuente_h2h,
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
    st.header("📊 Análisis del partido")

    fuentes = analisis["fuentes"]

    st.caption(
        f"Historial local: {fuentes['local']} | "
        f"Historial visitante: {fuentes['visitante']} | "
        f"H2H: {fuentes['h2h']}"
    )

    tab_local, tab_visitante, tab_h2h = st.tabs(
        [
            partido["Local"],
            partido["Visitante"],
            "Enfrentamientos directos",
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

    with tab_h2h:
        resumen_h2h = analisis["resumen_h2h"]

        if resumen_h2h is None:
            st.info(
                "No hay enfrentamientos directos disponibles. "
                "El resto del análisis se calculó con la forma "
                "reciente de ambos equipos."
            )
        else:
            h1, h2, h3 = st.columns(3)
            h1.metric(
                f"Victorias {partido['Local']}",
                resumen_h2h["victorias_local"],
            )
            h2.metric(
                "Empates",
                resumen_h2h["empates"],
            )
            h3.metric(
                f"Victorias {partido['Visitante']}",
                resumen_h2h["victorias_visitante"],
            )

            st.dataframe(
                analisis["tabla_h2h"][
                    [
                        "Fecha",
                        "Local",
                        "Marcador",
                        "Visitante",
                    ]
                ],
                use_container_width=True,
                hide_index=True,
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

    p4, p5, p6 = st.columns(3)
    p4.metric(
        "Más de 1.5 goles",
        f"{probabilidades['mas_15']}%",
    )
    p5.metric(
        "Más de 2.5 goles",
        f"{probabilidades['mas_25']}%",
    )
    p6.metric(
        "Ambos marcan",
        f"{probabilidades['btts']}%",
    )

    st.write(
        f"**Marcador estadístico probable:** "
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
    st.subheader("🔥 Tendencias")

    for tendencia in analisis["tendencias"]:
        st.write(f"• {tendencia}")

    st.divider()
    st.subheader("🤖 Lectura del partido")
    st.info(analisis["texto"])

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
        "No garantizan resultados ni constituyen una apuesta segura."
    )
