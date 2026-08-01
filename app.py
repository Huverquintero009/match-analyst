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
    "Consulta partidos, revisa la forma reciente y genera "
    "probabilidades estadísticas con dos proveedores."
)

ZONA_COLOMBIA = ZoneInfo("America/Bogota")
API_FOOTBALL_BASE = "https://v3.football.api-sports.io"
FOOTBALL_DATA_BASE = "https://api.football-data.org/v4"
CACHE_VERSION = "beta_v4"

ESTADOS_FINALIZADOS = {"FT", "AET", "PEN"}

try:
    API_FOOTBALL_KEY = str(
        st.secrets.get("API_FOOTBALL_KEY", "")
    ).strip()
    FOOTBALL_DATA_API_KEY = str(
        st.secrets["FOOTBALL_DATA_API_KEY"]
    ).strip()
    SUPABASE_URL = str(st.secrets["SUPABASE_URL"]).strip()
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

try:
    supabase: Client = create_client(
        SUPABASE_URL,
        SUPABASE_SECRET_KEY,
    )
except Exception as error:
    st.error("No fue posible iniciar Supabase.")
    st.exception(error)
    st.stop()


# =========================================================
# UTILIDADES
# =========================================================
def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def hoy_colombia():
    return datetime.now(ZONA_COLOMBIA).date()


def formatear_fecha(fecha_texto: str | None) -> str:
    if not fecha_texto:
        return "Sin fecha"

    try:
        fecha = datetime.fromisoformat(
            fecha_texto.replace("Z", "+00:00")
        )
        return fecha.astimezone(ZONA_COLOMBIA).strftime(
            "%d/%m/%Y %I:%M %p"
        )
    except Exception:
        return fecha_texto


def fecha_supabase(fecha_texto: str) -> datetime:
    return datetime.fromisoformat(
        fecha_texto.replace("Z", "+00:00")
    )


# =========================================================
# SUPABASE
# =========================================================
def comprobar_supabase() -> bool:
    try:
        (
            supabase.table("api_cache")
            .select("id")
            .limit(1)
            .execute()
        )
        return True
    except Exception:
        return False


def leer_cache(cache_key: str):
    try:
        resultado = (
            supabase.table("api_cache")
            .select("response_data, expires_at")
            .eq("cache_key", cache_key)
            .limit(1)
            .execute()
        )

        if not resultado.data:
            return None

        registro = resultado.data[0]
        if fecha_supabase(registro["expires_at"]) <= ahora_utc():
            return None

        return registro["response_data"]
    except Exception as error:
        st.sidebar.caption(f"Error leyendo caché: {error}")
        return None


def guardar_cache(
    cache_key: str,
    endpoint: str,
    parametros: dict,
    datos: dict,
    horas_vigencia: int,
) -> None:
    creado = ahora_utc()
    registro = {
        "cache_key": cache_key,
        "endpoint": endpoint,
        "parameters": parametros,
        "response_data": datos,
        "created_at": creado.isoformat(),
        "expires_at": (
            creado + timedelta(hours=horas_vigencia)
        ).isoformat(),
    }

    try:
        (
            supabase.table("api_cache")
            .upsert(registro, on_conflict="cache_key")
            .execute()
        )
    except Exception as error:
        st.sidebar.caption(f"Error guardando caché: {error}")


if comprobar_supabase():
    st.sidebar.success("✅ Base de datos conectada")
else:
    st.sidebar.error("❌ No se pudo conectar con Supabase")

modo_debug = st.sidebar.checkbox(
    "🔧 Modo debug"
)


# =========================================================
# PROVEEDORES: PRUEBAS
# =========================================================
if st.sidebar.button("Probar API-Football"):
    try:
        respuesta = requests.get(
            f"{API_FOOTBALL_BASE}/status",
            headers=HEADERS_API_FOOTBALL,
            timeout=30,
        )
        datos = respuesta.json()
        st.sidebar.write(f"HTTP: {respuesta.status_code}")

        if datos.get("errors"):
            st.sidebar.error(str(datos["errors"]))
        else:
            st.sidebar.success("API-Football conectada")
            if modo_debug:
                st.sidebar.json(datos)
    except Exception as error:
        st.sidebar.error(str(error))


if st.sidebar.button("Probar Football-Data"):
    try:
        respuesta = requests.get(
            f"{FOOTBALL_DATA_BASE}/matches",
            headers=HEADERS_FOOTBALL_DATA,
            timeout=30,
        )
        datos = respuesta.json()
        st.sidebar.write(f"HTTP: {respuesta.status_code}")

        if respuesta.status_code == 200:
            st.sidebar.success("Football-Data conectada")
            st.sidebar.write(
                f"Partidos: {len(datos.get('matches', []))}"
            )
        else:
            st.sidebar.error(
                datos.get("message", str(datos))
            )
    except Exception as error:
        st.sidebar.error(str(error))


# =========================================================
# NORMALIZACIÓN
# Formato interno:
# {
#   fixture, league, teams, goals, _provider
# }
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
    "AWARDED": "FT",
}


def normalizar_partido_fd(partido: dict) -> dict:
    home = partido.get("homeTeam") or {}
    away = partido.get("awayTeam") or {}
    competition = partido.get("competition") or {}
    area = partido.get("area") or {}
    full_time = (
        (partido.get("score") or {}).get("fullTime") or {}
    )

    return {
        "fixture": {
            "id": partido.get("id"),
            "date": partido.get("utcDate"),
            "status": {
                "short": MAPA_ESTADOS_FD.get(
                    partido.get("status"),
                    partido.get("status"),
                )
            },
        },
        "league": {
            "name": competition.get("name"),
            "country": area.get("name"),
        },
        "teams": {
            "home": {
                "id": home.get("id"),
                "name": home.get("name") or home.get("shortName"),
                "logo": home.get("crest"),
            },
            "away": {
                "id": away.get("id"),
                "name": away.get("name") or away.get("shortName"),
                "logo": away.get("crest"),
            },
        },
        "goals": {
            "home": full_time.get("home"),
            "away": full_time.get("away"),
        },
        "_provider": "Football-Data",
    }


def normalizar_respuesta_fd(datos: dict) -> dict:
    partidos = [
        normalizar_partido_fd(item)
        for item in datos.get("matches", [])
    ]
    return {
        "response": partidos,
        "results": len(partidos),
        "errors": {},
        "_provider": "Football-Data",
    }


def marcar_api_football(datos: dict) -> dict:
    salida = dict(datos)
    salida.setdefault("response", [])
    salida.setdefault("results", len(salida["response"]))
    salida["_provider"] = "API-Football"

    for partido in salida["response"]:
        partido["_provider"] = "API-Football"

    return salida


# =========================================================
# CONSULTAS BÁSICAS
# =========================================================
def consulta_api_football(
    endpoint: str,
    parametros: dict | None = None,
) -> dict:
    if not API_FOOTBALL_KEY:
        return {
            "response": [],
            "results": 0,
            "errors": {
                "api_football": "No hay llave configurada."
            },
            "_provider": "API-Football",
        }

    try:
        respuesta = requests.get(
            f"{API_FOOTBALL_BASE}{endpoint}",
            headers=HEADERS_API_FOOTBALL,
            params=parametros or {},
            timeout=30,
        )
        datos = respuesta.json()

        if respuesta.status_code != 200:
            return {
                "response": [],
                "results": 0,
                "errors": {
                    "api_football": (
                        datos.get("message")
                        or str(datos)
                    )
                },
                "_provider": "API-Football",
            }

        if datos.get("errors"):
            datos["_provider"] = "API-Football"
            return datos

        return marcar_api_football(datos)

    except Exception as error:
        return {
            "response": [],
            "results": 0,
            "errors": {"api_football": str(error)},
            "_provider": "API-Football",
        }


def consulta_football_data(
    endpoint: str,
    parametros: dict | None = None,
) -> dict:
    try:
        respuesta = requests.get(
            f"{FOOTBALL_DATA_BASE}{endpoint}",
            headers=HEADERS_FOOTBALL_DATA,
            params=parametros or {},
            timeout=30,
        )
        datos = respuesta.json()

        if respuesta.status_code != 200:
            return {
                "response": [],
                "results": 0,
                "errors": {
                    "football_data": (
                        datos.get("message")
                        or str(datos)
                    )
                },
                "_provider": "Football-Data",
            }

        return normalizar_respuesta_fd(datos)

    except Exception as error:
        return {
            "response": [],
            "results": 0,
            "errors": {"football_data": str(error)},
            "_provider": "Football-Data",
        }


# =========================================================
# PARTIDOS DEL DÍA: SUPABASE -> API-FOOTBALL -> FOOTBALL-DATA
# =========================================================
def consultar_partidos_fecha(fecha_consulta: str):
    cache_key = (
        f"{CACHE_VERSION}_matches_{fecha_consulta}"
    )
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado, (
            f"Base de datos ({guardado.get('_provider', 'N/D')})"
        )

    datos_api = consulta_api_football(
        "/fixtures",
        {
            "date": fecha_consulta,
            "timezone": "America/Bogota",
        },
    )

    if (
        not datos_api.get("errors")
        and datos_api.get("response")
    ):
        guardar_cache(
            cache_key,
            "api_football:/fixtures",
            {"date": fecha_consulta},
            datos_api,
            2,
        )
        return datos_api, "API-Football"

    datos_fd = consulta_football_data(
        "/matches",
        {
            "dateFrom": fecha_consulta,
            "dateTo": fecha_consulta,
        },
    )

    if (
        not datos_fd.get("errors")
        and datos_fd.get("response")
    ):
        guardar_cache(
            cache_key,
            "football_data:/matches",
            {
                "dateFrom": fecha_consulta,
                "dateTo": fecha_consulta,
            },
            datos_fd,
            2,
        )
        return datos_fd, "Football-Data"

    return {
        "response": [],
        "results": 0,
        "errors": {
            "API-Football": datos_api.get("errors", {}),
            "Football-Data": datos_fd.get("errors", {}),
        },
    }, "Sin proveedor"


# =========================================================
# HISTORIAL POR PROVEEDOR
# =========================================================
def consultar_historial_api(
    team_id: int,
    cantidad: int,
):
    cache_key = (
        f"{CACHE_VERSION}_api_team_{team_id}_{cantidad}"
    )
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado, "Base de datos (API-Football)"

    datos = consulta_api_football(
        "/fixtures",
        {
            "team": team_id,
            "last": cantidad,
        },
    )

    if datos.get("response"):
        guardar_cache(
            cache_key,
            "api_football:/fixtures",
            {"team": team_id, "last": cantidad},
            datos,
            12,
        )

    return datos, "API-Football"


def consultar_historial_fd(
    team_id: int,
    cantidad: int,
):
    cache_key = (
        f"{CACHE_VERSION}_fd_team_{team_id}_{cantidad}"
    )
    guardado = leer_cache(cache_key)

    if guardado is not None:
        return guardado, "Base de datos (Football-Data)"

    datos = consulta_football_data(
        f"/teams/{team_id}/matches",
        {
            "status": "FINISHED",
            "limit": cantidad,
        },
    )

    if datos.get("response"):
        datos["response"] = datos["response"][-cantidad:]
        datos["results"] = len(datos["response"])
        guardar_cache(
            cache_key,
            f"football_data:/teams/{team_id}/matches",
            {"status": "FINISHED", "limit": cantidad},
            datos,
            12,
        )

    return datos, "Football-Data"


def consultar_ultimos_partidos(
    team_id: int,
    cantidad: int,
    proveedor: str,
):
    if proveedor == "Football-Data":
        return consultar_historial_fd(team_id, cantidad)
    return consultar_historial_api(team_id, cantidad)


def consultar_h2h(
    home_id: int,
    away_id: int,
    cantidad: int,
    proveedor: str,
):
    ids = sorted([home_id, away_id])

    if proveedor == "API-Football":
        cache_key = (
            f"{CACHE_VERSION}_api_h2h_{ids[0]}_{ids[1]}"
        )
        guardado = leer_cache(cache_key)
        if guardado is not None:
            return guardado, "Base de datos (API-Football)"

        datos = consulta_api_football(
            "/fixtures",
            {
                "h2h": f"{home_id}-{away_id}",
                "last": cantidad,
            },
        )

        if datos.get("response"):
            guardar_cache(
                cache_key,
                "api_football:/fixtures",
                {
                    "h2h": f"{home_id}-{away_id}",
                    "last": cantidad,
                },
                datos,
                168,
            )
        return datos, "API-Football"

    # Football-Data no tiene H2H directo en el plan básico.
    # Se filtra desde el historial ampliado del equipo local.
    datos, fuente = consultar_historial_fd(home_id, 50)
    enfrentamientos = []

    for item in datos.get("response", []):
        equipos = item.get("teams", {})
        ids_partido = {
            equipos.get("home", {}).get("id"),
            equipos.get("away", {}).get("id"),
        }
        if ids_partido == {home_id, away_id}:
            enfrentamientos.append(item)

    respuesta = {
        "response": enfrentamientos[-cantidad:],
        "results": len(enfrentamientos[-cantidad:]),
        "errors": {},
        "_provider": "Football-Data",
    }
    return respuesta, fuente


# =========================================================
# TABLAS Y ANÁLISIS
# =========================================================
def construir_tabla_partidos(datos: dict) -> pd.DataFrame:
    registros = []
    proveedor = datos.get("_provider", "Desconocido")

    for item in datos.get("response", []):
        fixture = item.get("fixture") or {}
        league = item.get("league") or {}
        teams = item.get("teams") or {}
        home = teams.get("home") or {}
        away = teams.get("away") or {}

        registros.append({
            "ID partido": fixture.get("id"),
            "Fecha": formatear_fecha(fixture.get("date")),
            "País": league.get("country"),
            "Liga": league.get("name"),
            "Local": home.get("name"),
            "Visitante": away.get("name"),
            "Estado": (
                fixture.get("status") or {}
            ).get("short"),
            "ID local": home.get("id"),
            "ID visitante": away.get("id"),
            "Logo local": home.get("logo"),
            "Logo visitante": away.get("logo"),
            "Proveedor": item.get("_provider", proveedor),
        })

    return pd.DataFrame(registros)


def analizar_equipo(
    datos: dict,
    team_id: int,
):
    registros = []

    for item in datos.get("response", []):
        fixture = item.get("fixture") or {}
        status = (
            fixture.get("status") or {}
        ).get("short")

        if status not in ESTADOS_FINALIZADOS:
            continue

        teams = item.get("teams") or {}
        goals = item.get("goals") or {}
        home_goals = goals.get("home")
        away_goals = goals.get("away")

        if home_goals is None or away_goals is None:
            continue

        is_home = (
            (teams.get("home") or {}).get("id") == team_id
        )

        gf = home_goals if is_home else away_goals
        gc = away_goals if is_home else home_goals

        if gf > gc:
            result, icon = "G", "🟢"
        elif gf == gc:
            result, icon = "E", "🟡"
        else:
            result, icon = "P", "🔴"

        total = home_goals + away_goals

        registros.append({
            "Fecha": formatear_fecha(
                fixture.get("date")
            ).split(" ")[0],
            "Liga": (item.get("league") or {}).get("name"),
            "Local": (teams.get("home") or {}).get("name"),
            "Marcador": f"{home_goals} - {away_goals}",
            "Visitante": (teams.get("away") or {}).get("name"),
            "Condición": "Local" if is_home else "Visitante",
            "Resultado": result,
            "Forma": icon,
            "Goles favor": gf,
            "Goles contra": gc,
            "Goles totales": total,
            "Más 1.5": int(total >= 2),
            "Más 2.5": int(total >= 3),
            "Ambos marcan": int(
                home_goals > 0 and away_goals > 0
            ),
            "Marcó": int(gf > 0),
            "Recibió": int(gc > 0),
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    total_partidos = len(tabla)
    wins = int((tabla["Resultado"] == "G").sum())
    draws = int((tabla["Resultado"] == "E").sum())
    losses = int((tabla["Resultado"] == "P").sum())

    resumen = {
        "partidos": total_partidos,
        "victorias": wins,
        "empates": draws,
        "derrotas": losses,
        "puntos_promedio": round(
            (wins * 3 + draws) / total_partidos,
            2,
        ),
        "promedio_favor": round(
            tabla["Goles favor"].mean(), 2
        ),
        "promedio_contra": round(
            tabla["Goles contra"].mean(), 2
        ),
        "promedio_total": round(
            tabla["Goles totales"].mean(), 2
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100, 1
        ),
        "porcentaje_mas_25": round(
            tabla["Más 2.5"].mean() * 100, 1
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100, 1
        ),
        "porcentaje_marca": round(
            tabla["Marcó"].mean() * 100, 1
        ),
        "porcentaje_recibe": round(
            tabla["Recibió"].mean() * 100, 1
        ),
        "forma": " ".join(tabla["Forma"].tolist()),
    }

    return tabla, resumen


def analizar_h2h(
    datos: dict,
    home_id: int,
    away_id: int,
):
    registros = []
    home_wins = 0
    away_wins = 0
    draws = 0

    for item in datos.get("response", []):
        fixture = item.get("fixture") or {}
        status = (
            fixture.get("status") or {}
        ).get("short")

        if status not in ESTADOS_FINALIZADOS:
            continue

        teams = item.get("teams") or {}
        goals = item.get("goals") or {}
        hg = goals.get("home")
        ag = goals.get("away")

        if hg is None or ag is None:
            continue

        actual_home_id = (
            teams.get("home") or {}
        ).get("id")
        actual_away_id = (
            teams.get("away") or {}
        ).get("id")

        if hg > ag:
            winner = actual_home_id
        elif ag > hg:
            winner = actual_away_id
        else:
            winner = None

        if winner == home_id:
            home_wins += 1
        elif winner == away_id:
            away_wins += 1
        else:
            draws += 1

        total = hg + ag

        registros.append({
            "Fecha": formatear_fecha(
                fixture.get("date")
            ).split(" ")[0],
            "Local": (teams.get("home") or {}).get("name"),
            "Marcador": f"{hg} - {ag}",
            "Visitante": (teams.get("away") or {}).get("name"),
            "Goles totales": total,
            "Más 1.5": int(total >= 2),
            "Más 2.5": int(total >= 3),
            "Ambos marcan": int(hg > 0 and ag > 0),
        })

    tabla = pd.DataFrame(registros)

    if tabla.empty:
        return tabla, None

    resumen = {
        "partidos": len(tabla),
        "victorias_local": home_wins,
        "empates": draws,
        "victorias_visitante": away_wins,
        "promedio_goles": round(
            tabla["Goles totales"].mean(), 2
        ),
        "porcentaje_mas_15": round(
            tabla["Más 1.5"].mean() * 100, 1
        ),
        "porcentaje_mas_25": round(
            tabla["Más 2.5"].mean() * 100, 1
        ),
        "porcentaje_btts": round(
            tabla["Ambos marcan"].mean() * 100, 1
        ),
    }
    return tabla, resumen


# =========================================================
# PROBABILIDADES
# =========================================================
def poisson(expected: float, goals: int) -> float:
    return (
        math.exp(-expected)
        * expected ** goals
        / math.factorial(goals)
    )


def calcular_probabilidades(
    local: dict,
    visitante: dict,
):
    expected_home = max(
        0.1,
        min(
            (
                local["promedio_favor"]
                + visitante["promedio_contra"]
            ) / 2,
            4.0,
        ),
    )
    expected_away = max(
        0.1,
        min(
            (
                visitante["promedio_favor"]
                + local["promedio_contra"]
            ) / 2,
            4.0,
        ),
    )

    matrix = {
        (h, a): poisson(expected_home, h)
        * poisson(expected_away, a)
        for h in range(7)
        for a in range(7)
    }

    p_home = sum(
        p for (h, a), p in matrix.items() if h > a
    )
    p_draw = sum(
        p for (h, a), p in matrix.items() if h == a
    )
    p_away = sum(
        p for (h, a), p in matrix.items() if a > h
    )
    p_over15 = sum(
        p for (h, a), p in matrix.items() if h + a >= 2
    )
    p_over25 = sum(
        p for (h, a), p in matrix.items() if h + a >= 3
    )
    p_btts = sum(
        p for (h, a), p in matrix.items()
        if h > 0 and a > 0
    )
    score = max(matrix, key=matrix.get)

    return {
        "goles_esperados_local": round(expected_home, 2),
        "goles_esperados_visitante": round(expected_away, 2),
        "local": round(p_home * 100, 1),
        "empate": round(p_draw * 100, 1),
        "visitante": round(p_away * 100, 1),
        "local_empate": round(
            (p_home + p_draw) * 100, 1
        ),
        "visitante_empate": round(
            (p_away + p_draw) * 100, 1
        ),
        "mas_15": round(p_over15 * 100, 1),
        "mas_25": round(p_over25 * 100, 1),
        "btts": round(p_btts * 100, 1),
        "marcador": f"{score[0]} - {score[1]}",
    }


def combinar_con_tendencias(
    probabilidades: dict,
    local: dict,
    visitante: dict,
    h2h: dict | None,
):
    h2h_over15 = (
        h2h["porcentaje_mas_15"] if h2h else 50
    )
    h2h_over25 = (
        h2h["porcentaje_mas_25"] if h2h else 50
    )
    h2h_btts = (
        h2h["porcentaje_btts"] if h2h else 50
    )

    salida = dict(probabilidades)
    salida["mas_15"] = round(
        probabilidades["mas_15"] * 0.45
        + local["porcentaje_mas_15"] * 0.20
        + visitante["porcentaje_mas_15"] * 0.20
        + h2h_over15 * 0.15,
        1,
    )
    salida["mas_25"] = round(
        probabilidades["mas_25"] * 0.45
        + local["porcentaje_mas_25"] * 0.20
        + visitante["porcentaje_mas_25"] * 0.20
        + h2h_over25 * 0.15,
        1,
    )
    salida["btts"] = round(
        probabilidades["btts"] * 0.45
        + local["porcentaje_btts"] * 0.20
        + visitante["porcentaje_btts"] * 0.20
        + h2h_btts * 0.15,
        1,
    )
    return salida


def crear_recomendacion(prob: dict):
    mercados = [
        ("Más de 1.5 goles", prob["mas_15"]),
        ("Local o empate", prob["local_empate"]),
        ("Visitante o empate", prob["visitante_empate"]),
        ("Más de 2.5 goles", prob["mas_25"]),
        ("Ambos marcan", prob["btts"]),
    ]
    mercados.sort(key=lambda x: x[1], reverse=True)

    principal = {
        "mercado": mercados[0][0],
        "probabilidad": mercados[0][1],
    }
    alternativa = {
        "mercado": mercados[1][0],
        "probabilidad": mercados[1][1],
    }

    valor = principal["probabilidad"]
    if valor >= 78:
        confianza = "Alta"
    elif valor >= 68:
        confianza = "Media-alta"
    elif valor >= 58:
        confianza = "Media"
    else:
        confianza = "Baja"

    return principal, alternativa, confianza


def crear_tendencias(
    nombre_local: str,
    nombre_visitante: str,
    local: dict,
    visitante: dict,
    h2h: dict | None,
):
    tendencias = []

    if local["porcentaje_marca"] >= 70:
        tendencias.append(
            f"{nombre_local} marcó en el "
            f"{local['porcentaje_marca']}% de sus partidos."
        )
    if visitante["porcentaje_marca"] >= 70:
        tendencias.append(
            f"{nombre_visitante} marcó en el "
            f"{visitante['porcentaje_marca']}% de sus partidos."
        )
    if local["porcentaje_recibe"] >= 70:
        tendencias.append(
            f"{nombre_local} recibió gol en el "
            f"{local['porcentaje_recibe']}% de sus partidos."
        )
    if visitante["porcentaje_recibe"] >= 70:
        tendencias.append(
            f"{nombre_visitante} recibió gol en el "
            f"{visitante['porcentaje_recibe']}% de sus partidos."
        )

    if (
        local["porcentaje_mas_15"]
        + visitante["porcentaje_mas_15"]
    ) / 2 >= 70:
        tendencias.append(
            "La forma reciente favorece al menos dos goles."
        )

    if h2h and h2h["porcentaje_mas_15"] >= 70:
        tendencias.append(
            "Los enfrentamientos directos también favorecen "
            "más de 1.5 goles."
        )

    if not tendencias:
        tendencias.append(
            "Los indicadores son mixtos; no hay una tendencia "
            "dominante."
        )

    return tendencias


def crear_texto(
    nombre_local: str,
    nombre_visitante: str,
    local: dict,
    visitante: dict,
    prob: dict,
    principal: dict,
    h2h: dict | None,
):
    if (
        local["puntos_promedio"]
        > visitante["puntos_promedio"] + 0.4
    ):
        forma = (
            f"{nombre_local} llega con mejor forma reciente."
        )
    elif (
        visitante["puntos_promedio"]
        > local["puntos_promedio"] + 0.4
    ):
        forma = (
            f"{nombre_visitante} llega con mejor forma reciente."
        )
    else:
        forma = (
            "Los equipos llegan con una forma reciente equilibrada."
        )

    historia = ""
    if h2h:
        historia = (
            f" En {h2h['partidos']} enfrentamientos directos, "
            f"el promedio fue de {h2h['promedio_goles']} goles."
        )

    return (
        f"{forma} El modelo estima "
        f"{prob['goles_esperados_local']} goles para "
        f"{nombre_local} y "
        f"{prob['goles_esperados_visitante']} para "
        f"{nombre_visitante}.{historia} "
        f"El mercado con mayor respaldo es "
        f"**{principal['mercado']}** "
        f"({principal['probabilidad']}%)."
    )


# =========================================================
# UI
# =========================================================
hoy = hoy_colombia()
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
fecha = opciones_fecha[dia]
st.write(
    f"**Fecha seleccionada:** {fecha.strftime('%d/%m/%Y')}"
)

if st.button(
    "Buscar partidos",
    type="primary",
    use_container_width=True,
):
    with st.spinner("Consultando partidos..."):
        datos, fuente = consultar_partidos_fecha(
            fecha.isoformat()
        )

    if datos.get("errors") and not datos.get("response"):
        st.error(
            "Los proveedores no pudieron entregar partidos:"
        )
        st.json(datos["errors"])
    else:
        tabla = construir_tabla_partidos(datos)

        if tabla.empty:
            st.warning(
                "No se encontraron partidos para esa fecha."
            )
        else:
            st.session_state["partidos"] = tabla
            st.session_state["fuente_partidos"] = fuente
            st.success(
                f"Se encontraron {len(tabla)} partidos."
            )
            st.caption(f"Fuente: {fuente}")


if "partidos" in st.session_state:
    tabla = st.session_state["partidos"].copy()

    st.divider()
    st.subheader("Partidos disponibles")
    st.caption(
        f"Datos cargados desde: "
        f"{st.session_state.get('fuente_partidos', 'N/D')}"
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
        filtrada = filtrada[filtrada["País"] == pais]

    with c2:
        ligas = sorted(
            filtrada["Liga"].dropna().unique().tolist()
        )
        liga = st.selectbox(
            "Filtrar por liga",
            ["Todas"] + ligas,
        )

    if liga != "Todas":
        filtrada = filtrada[filtrada["Liga"] == liga]

    busqueda = st.text_input(
        "Buscar un equipo",
        placeholder="Ejemplo: Nacional, Benfica, Flamengo...",
    )

    if busqueda:
        filtrada = filtrada[
            filtrada["Local"].str.contains(
                busqueda, case=False, na=False
            )
            |
            filtrada["Visitante"].str.contains(
                busqueda, case=False, na=False
            )
        ]

    if filtrada.empty:
        st.warning("No hay partidos con esos filtros.")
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
                    "Proveedor",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

        filtrada = filtrada.reset_index(drop=True)
        opciones = [
            (
                f"{i} | {row['Liga']} | "
                f"{row['Local']} vs {row['Visitante']}"
            )
            for i, row in filtrada.iterrows()
        ]

        seleccion = st.selectbox(
            "Selecciona el partido",
            opciones,
        )
        indice = int(seleccion.split("|")[0].strip())
        partido = filtrada.iloc[indice]

        st.divider()
        st.subheader("Partido seleccionado")

        local_col, vs_col, visit_col = st.columns(
            [4, 1, 4]
        )

        with local_col:
            if partido.get("Logo local"):
                st.image(partido["Logo local"], width=80)
            st.metric("Equipo local", partido["Local"])

        with vs_col:
            st.markdown("## VS")

        with visit_col:
            if partido.get("Logo visitante"):
                st.image(partido["Logo visitante"], width=80)
            st.metric(
                "Equipo visitante",
                partido["Visitante"],
            )

        st.write(f"**Fecha:** {partido['Fecha']}")
        st.write(f"**Liga:** {partido['Liga']}")
        st.write(f"**País:** {partido['País']}")
        st.write(f"**Proveedor:** {partido['Proveedor']}")

        if st.button(
            "Analizar partido",
            type="primary",
            use_container_width=True,
        ):
            progress = st.progress(0)
            message = st.empty()
            provider = str(partido["Proveedor"])

            message.write("Consultando historial local...")
            progress.progress(20)
            datos_local, fuente_local = (
                consultar_ultimos_partidos(
                    int(partido["ID local"]),
                    10,
                    provider,
                )
            )

            message.write("Consultando historial visitante...")
            progress.progress(40)
            datos_visitante, fuente_visitante = (
                consultar_ultimos_partidos(
                    int(partido["ID visitante"]),
                    10,
                    provider,
                )
            )

            message.write("Consultando enfrentamientos...")
            progress.progress(60)
            datos_h2h, fuente_h2h = consultar_h2h(
                int(partido["ID local"]),
                int(partido["ID visitante"]),
                10,
                provider,
            )

            tabla_local, resumen_local = analizar_equipo(
                datos_local,
                int(partido["ID local"]),
            )
            tabla_visitante, resumen_visitante = analizar_equipo(
                datos_visitante,
                int(partido["ID visitante"]),
            )
            tabla_h2h, resumen_h2h = analizar_h2h(
                datos_h2h,
                int(partido["ID local"]),
                int(partido["ID visitante"]),
            )

            if modo_debug:
                with st.expander(
                    "🔎 Diagnóstico de datos",
                    expanded=True,
                ):
                    st.write(
                        "Proveedor del partido:", provider
                    )
                    st.write(
                        "Local:",
                        fuente_local,
                        "recibidos:",
                        datos_local.get("results", 0),
                        "procesados:",
                        0 if resumen_local is None
                        else resumen_local["partidos"],
                    )
                    st.json(datos_local)
                    st.write(
                        "Visitante:",
                        fuente_visitante,
                        "recibidos:",
                        datos_visitante.get("results", 0),
                        "procesados:",
                        0 if resumen_visitante is None
                        else resumen_visitante["partidos"],
                    )
                    st.json(datos_visitante)
                    st.write(
                        "H2H:",
                        fuente_h2h,
                        "recibidos:",
                        datos_h2h.get("results", 0),
                    )
                    st.json(datos_h2h)

            if resumen_local is None or resumen_visitante is None:
                faltantes = []

                if resumen_local is None:
                    faltantes.append(
                        f"{partido['Local']}: "
                        f"{datos_local.get('results', 0)} "
                        "partidos recibidos."
                    )
                if resumen_visitante is None:
                    faltantes.append(
                        f"{partido['Visitante']}: "
                        f"{datos_visitante.get('results', 0)} "
                        "partidos recibidos."
                    )

                st.error(
                    "No fue posible generar el análisis. "
                    + " | ".join(faltantes)
                )

                if datos_local.get("errors"):
                    st.json(datos_local["errors"])
                if datos_visitante.get("errors"):
                    st.json(datos_visitante["errors"])

                st.stop()

            message.write("Calculando probabilidades...")
            progress.progress(80)

            prob = calcular_probabilidades(
                resumen_local,
                resumen_visitante,
            )
            prob = combinar_con_tendencias(
                prob,
                resumen_local,
                resumen_visitante,
                resumen_h2h,
            )
            principal, alternativa, confianza = (
                crear_recomendacion(prob)
            )
            tendencias = crear_tendencias(
                partido["Local"],
                partido["Visitante"],
                resumen_local,
                resumen_visitante,
                resumen_h2h,
            )
            texto = crear_texto(
                partido["Local"],
                partido["Visitante"],
                resumen_local,
                resumen_visitante,
                prob,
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
                "probabilidades": prob,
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

            progress.progress(100)
            message.success("Análisis completado.")


# =========================================================
# RESULTADO
# =========================================================
if "analisis" in st.session_state:
    analisis = st.session_state["analisis"]
    partido = analisis["partido"]

    st.divider()
    st.header("📊 Análisis del partido")

    st.caption(
        f"Fuentes: local — {analisis['fuentes']['local']} | "
        f"visitante — {analisis['fuentes']['visitante']} | "
        f"H2H — {analisis['fuentes']['h2h']}"
    )

    tab_local, tab_visit, tab_h2h = st.tabs(
        [
            partido["Local"],
            partido["Visitante"],
            "Enfrentamientos directos",
        ]
    )

    def mostrar_equipo(
        nombre: str,
        tabla_equipo: pd.DataFrame,
        resumen: dict,
    ):
        st.markdown(f"### {nombre}")
        st.markdown(
            f"**Forma reciente:** {resumen['forma']}"
        )

        a, b, c = st.columns(3)
        a.metric("Victorias", resumen["victorias"])
        b.metric("Empates", resumen["empates"])
        c.metric("Derrotas", resumen["derrotas"])

        d, e, f = st.columns(3)
        d.metric(
            "Goles a favor / partido",
            resumen["promedio_favor"],
        )
        e.metric(
            "Goles recibidos / partido",
            resumen["promedio_contra"],
        )
        f.metric(
            "Goles totales / partido",
            resumen["promedio_total"],
        )

        st.dataframe(
            tabla_equipo[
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

    with tab_local:
        mostrar_equipo(
            partido["Local"],
            analisis["tabla_local"],
            analisis["resumen_local"],
        )

    with tab_visit:
        mostrar_equipo(
            partido["Visitante"],
            analisis["tabla_visitante"],
            analisis["resumen_visitante"],
        )

    with tab_h2h:
        h2h = analisis["resumen_h2h"]

        if h2h is None:
            st.info(
                "No se encontraron enfrentamientos directos "
                "suficientes. El resto del análisis sí es válido."
            )
        else:
            a, b, c = st.columns(3)
            a.metric(
                f"Victorias {partido['Local']}",
                h2h["victorias_local"],
            )
            b.metric("Empates", h2h["empates"])
            c.metric(
                f"Victorias {partido['Visitante']}",
                h2h["victorias_visitante"],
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

    prob = analisis["probabilidades"]

    st.divider()
    st.subheader("📈 Probabilidades estimadas")

    a, b, c = st.columns(3)
    a.metric("Gana local", f"{prob['local']}%")
    b.metric("Empate", f"{prob['empate']}%")
    c.metric("Gana visitante", f"{prob['visitante']}%")

    d, e, f = st.columns(3)
    d.metric("Más de 1.5 goles", f"{prob['mas_15']}%")
    e.metric("Más de 2.5 goles", f"{prob['mas_25']}%")
    f.metric("Ambos marcan", f"{prob['btts']}%")

    st.write(
        f"**Marcador estadístico probable:** "
        f"{prob['marcador']}"
    )
    st.write(
        f"**Goles esperados:** {partido['Local']} "
        f"{prob['goles_esperados_local']} — "
        f"{prob['goles_esperados_visitante']} "
        f"{partido['Visitante']}"
    )

    st.divider()
    st.subheader("🔥 Tendencias")
    for tendencia in analisis["tendencias"]:
        st.write(f"• {tendencia}")

    st.divider()
    st.subheader("🤖 Análisis")
    st.info(analisis["texto"])

    st.subheader("🎯 Recomendación principal")
    principal = analisis["principal"]
    st.success(
        f"**{principal['mercado']}**\n\n"
        f"Probabilidad estimada: "
        f"**{principal['probabilidad']}%**\n\n"
        f"Confianza: **{analisis['confianza']}**"
    )

    alternativa = analisis["alternativa"]
    st.write(
        f"**Alternativa:** {alternativa['mercado']} — "
        f"{alternativa['probabilidad']}%"
    )

    st.warning(
        "Estas son estimaciones estadísticas y no garantizan "
        "el resultado. Úsalas como apoyo, no como certeza."
    )
