import requests
from typing import Dict, Any, Tuple, Optional
from src.config import BASE_URL_FOOTBALL, CREDENTIALS
from src.db.supabase_client import leer_cache, guardar_cache

class FootballClient:
    def __init__(self):
        self.api_key = CREDENTIALS.get("API_FOOTBALL_KEY") if CREDENTIALS else None
        self.headers = {
            "x-apisports-key": self.api_key
        } if self.api_key else {}
        self.base_url = BASE_URL_FOOTBALL

    def _request(self, endpoint: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """
        Realiza una petición directa a la API.
        """
        if not self.api_key:
            raise ValueError("API_FOOTBALL_KEY no está configurada en las credenciales.")
            
        url = f"{self.base_url}{endpoint}"
        respuesta = requests.get(url, headers=self.headers, params=params, timeout=30)
        respuesta.raise_for_status()
        
        datos = respuesta.json()
        if datos.get("errors"):
            errors = datos.get("errors")
            if isinstance(errors, dict) and len(errors) > 0:
                raise ValueError(f"Error de API-Football: {errors}")
            elif isinstance(errors, list) and len(errors) > 0:
                raise ValueError(f"Error de API-Football: {errors}")
                
        return datos

    def consultar_con_cache(
        self, 
        cache_key: str, 
        endpoint: str, 
        params: Dict[str, Any], 
        horas_vigencia: int
    ) -> Tuple[Dict[str, Any], str]:
        """
        Consulta con caché en Supabase.
        1. Intenta leer de Supabase.
        2. Si no expira ni falla, lo devuelve.
        3. Si no, consulta la API y guarda el resultado.
        """
        datos_guardados = leer_cache(cache_key)
        if datos_guardados is not None:
            return datos_guardados, "Base de datos"
            
        # Petición a la API real
        datos = self._request(endpoint, params)
        
        # Guardar en caché
        guardar_cache(
            cache_key=cache_key,
            endpoint=endpoint,
            parametros=params,
            datos=datos,
            horas_vigencia=horas_vigencia
        )
        
        return datos, "API-Football"

    def get_fixtures_by_date(self, date_str: str) -> Tuple[Dict[str, Any], str]:
        """
        Consulta partidos de una fecha en huso horario de Colombia.
        """
        return self.consultar_con_cache(
            cache_key=f"fixtures_date_{date_str}",
            endpoint="/fixtures",
            params={
                "date": date_str,
                "timezone": "America/Bogota"
            },
            horas_vigencia=2
        )

    def get_team_last_fixtures(self, team_id: int, last_n: int = 10) -> Tuple[Dict[str, Any], str]:
        """
        Consulta los últimos n partidos de un equipo.
        """
        return self.consultar_con_cache(
            cache_key=f"team_{team_id}_last_{last_n}",
            endpoint="/fixtures",
            params={
                "team": team_id,
                "last": last_n
            },
            horas_vigencia=12
        )

    def get_h2h_fixtures(self, team_id_1: int, team_id_2: int, last_n: int = 10) -> Tuple[Dict[str, Any], str]:
        """
        Consulta los enfrentamientos directos (H2H) de dos equipos.
        """
        ids_ordenados = sorted([team_id_1, team_id_2])
        cache_key = f"h2h_{ids_ordenados[0]}_{ids_ordenados[1]}_last_{last_n}"
        
        return self.consultar_con_cache(
            cache_key=cache_key,
            endpoint="/fixtures",
            params={
                "h2h": f"{team_id_1}-{team_id_2}",
                "last": last_n
            },
            horas_vigencia=168  # 7 días
        )

    def get_league_fixtures(
        self,
        league_id: int,
        season: int,
        last_n: int = 100
    ) -> Tuple[Dict[str, Any], str]:
        """
        Consulta los últimos n partidos de una liga en una temporada.
        """
        return self.consultar_con_cache(
            cache_key=f"league_{league_id}_season_{season}_last_{last_n}",
            endpoint="/fixtures",
            params={
                "league": league_id,
                "season": season,
                "last": last_n
            },
            horas_vigencia=12
        )

    def get_fixture_by_id(self, fixture_id: int, force_fresh: bool = False) -> Dict[str, Any]:
        """
        Obtiene un partido específico por su ID. Útil para sincronizar resultados.
        """
        cache_key = f"fixture_id_{fixture_id}"
        
        if not force_fresh:
            datos_guardados = leer_cache(cache_key)
            if datos_guardados is not None:
                return datos_guardados
                
        datos = self._request("/fixtures", {"id": fixture_id})
        
        # Si el partido está finalizado, guardamos con alta vigencia
        es_finalizado = False
        if datos.get("response") and len(datos["response"]) > 0:
            status = datos["response"][0].get("fixture", {}).get("status", {}).get("short")
            from src.config import ESTADOS_FINALIZADOS
            if status in ESTADOS_FINALIZADOS:
                es_finalizado = True
                
        horas = 720 if es_finalizado else 1
        
        guardar_cache(
            cache_key=cache_key,
            endpoint="/fixtures",
            parametros={"id": fixture_id},
            datos=datos,
            horas_vigencia=horas
        )
        
        return datos
