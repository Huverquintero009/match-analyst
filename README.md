# ⚡ Match Analyst

Dashboard de análisis y predicciones deportivas construido con Streamlit, Supabase, API-Football y Gemini.

## 📁 Estructura del proyecto

```
match-analyst/
├── .devcontainer/
│   └── devcontainer.json          # entorno de desarrollo reproducible (VS Code)
├── .streamlit/
│   └── config.toml                # tema visual (colores, dark mode)
├── src/
│   ├── api/
│   │   └── football_client.py     # cliente de API-Football (partidos, H2H, ligas)
│   ├── db/
│   │   └── supabase_client.py     # cliente de Supabase (caché, predicciones, backtesting)
│   ├── models/
│   │   ├── poisson_model.py       # modelo predictivo de Poisson (goles, probabilidades)
│   │   └── predictor.py           # modelos de predicción (scikit-learn / xgboost)
│   ├── services/
│   │   ├── analyst_service.py     # orquesta todo el flujo de análisis de un partido
│   │   ├── gemini_service.py      # análisis inteligente con Gemini (con respaldo clásico)
│   │   └── sync_service.py        # sincroniza predicciones pendientes con resultados reales
│   ├── ui/
│   │   ├── assets/
│   │   │   └── style.css          # estilos custom
│   │   ├── components/
│   │   │   ├── cards.py           # componentes visuales (card de partido)
│   │   │   └── charts.py          # gráficos Plotly reutilizables
│   │   ├── pages/
│   │   │   └── 1_Predicciones.py  # página de predicciones (placeholder)
│   │   ├── backtesting.py         # vista de backtesting y métricas de precisión
│   │   ├── dashboard.py           # dashboard principal de partidos del día
│   │   ├── helpers.py             # utilidades de UI (tablas, mostrar_equipo)
│   │   ├── leagues.py             # analítica de ligas
│   │   └── match_analyzer.py      # analizador predictivo de un partido
│   ├── config.py                  # configuración global (credenciales, constantes)
│   └── utils.py                   # utilidades generales (fechas, zona horaria)
├── app.py                         # punto de entrada de Streamlit
├── requirements.txt
└── README.md
```

**Regla de dependencias entre capas:** `ui` → `services` → (`db` + `models` + `api`). La UI nunca debe importar directo de `db` o `api`; siempre pasa por `services`.

## 🚀 Requisitos previos

- Python 3.10 o superior
- Una cuenta de [Supabase](https://supabase.com) (URL + API key secreta)
- Una API key de [API-Football](https://www.api-football.com/) para datos de partidos
- Una API key de [Google AI Studio](https://aistudio.google.com/app/apikey) para Gemini (opcional)

## 🔧 Instalación

### Opción A: entorno local

1. Clona el repositorio y entra a la carpeta:
   ```bash
   git clone <tu-repo>
   cd match-analyst
   ```

2. Crea y activa un entorno virtual:
   ```bash
   python -m venv .venv

   # Windows
   .venv\Scripts\activate

   # macOS / Linux
   source .venv/bin/activate
   ```

3. Instala las dependencias:
   ```bash
   pip install -r requirements.txt
   ```

### Opción B: Dev Container (VS Code)

Si usas VS Code con la extensión **Dev Containers**, abre la carpeta del proyecto y selecciona **"Reopen in Container"**. Esto crea el entorno automáticamente con Python 3.11 e instala las dependencias (`updateContentCommand` en `.devcontainer/devcontainer.json`).

## 🔑 Configuración de variables de entorno

Las credenciales se cargan desde `st.secrets` (recomendado para producción) o variables de entorno (`.env`).

Las variables necesarias son:

| Variable | Descripción | Obligatoria |
|---|---|---|
| `API_FOOTBALL_KEY` | API key de API-Football | Sí |
| `SUPABASE_URL` | URL de tu proyecto Supabase | Sí |
| `SUPABASE_SECRET_KEY` | Secret key de Supabase (no la anon key) | Sí |
| `GEMINI_API_KEY` | API key de Google Gemini | No (desactiva IA) |

### Usando `.streamlit/secrets.toml` (recomendado)

Crea el archivo `.streamlit/secrets.toml`:
```toml
API_FOOTBALL_KEY = "tu-api-key-de-football"
SUPABASE_URL = "https://tu-proyecto.supabase.co"
SUPABASE_SECRET_KEY = "tu-secret-key-de-supabase"
GEMINI_API_KEY = "tu-api-key-de-gemini"   # opcional
```

Este archivo ya está en `.gitignore`, nunca se sube al repo.

### Usando variables de entorno (alternativa)

```bash
# Windows PowerShell
$env:API_FOOTBALL_KEY="tu-api-key"
$env:SUPABASE_URL="https://tu-proyecto.supabase.co"
$env:SUPABASE_SECRET_KEY="tu-secret-key"
$env:GEMINI_API_KEY="tu-api-key"          # opcional
```

O crea un archivo `.env` y usa `python-dotenv` en tu entorno.

## ▶️ Inicializar el proyecto

Con el entorno activado y las variables configuradas, corre:

```bash
streamlit run app.py
```

La app quedará disponible en `http://localhost:8501`.

## 🗄️ Configuración de Supabase (mínima)

El proyecto requiere al menos las siguientes tablas:

### Tabla `api_cache`

Caché de respuestas de API-Football para evitar consultas repetidas.

| columna | tipo |
|---|---|
| id | uuid (default gen_random_uuid()) |
| cache_key | text (unique) |
| endpoint | text |
| parameters | jsonb |
| response_data | jsonb |
| created_at | timestamptz |
| expires_at | timestamptz |

### Tabla `predictions`

Almacena las predicciones generadas para backtesting.

| columna | tipo |
|---|---|
| fixture_id | bigint (primary key) |
| match_date | timestamptz |
| home_team | text |
| away_team | text |
| league_id | bigint |
| league_name | text |
| prob_home | real |
| prob_draw | real |
| prob_away | real |
| prob_over_15 | real |
| prob_over_25 | real |
| prob_btts | real |
| expected_score_home | real |
| expected_score_away | real |
| most_probable_score | text |
| recommendation_primary | text |
| recommendation_secondary | text |
| confidence | text |
| status | text (default 'pending') |
| actual_score_home | smallint |
| actual_score_away | smallint |
| actual_outcome | text |
| is_primary_correct | boolean |
| is_secondary_correct | boolean |

## 🧩 Módulos principales

- **Dashboard** (`dashboard.py`): Consulta partidos del día por fecha, filtra por país/liga/equipo y guarda selección para análisis.
- **Analizador de Partido** (`match_analyzer.py`): Ejecuta el análisis predictivo completo de un partido: estadísticas, Poisson, tendencias, IA, recomendaciones y guarda predicción en BD.
- **Analítica de Ligas** (`leagues.py`): Estadísticas agregadas de ligas populares (distribución de resultados, goles, BTTS, etc.).
- **Backtesting** (`backtesting.py`): Evalúa la precisión histórica de las predicciones guardadas por nivel de confianza y por liga.

## 🧪 Próximos pasos sugeridos

- [ ] Completar la página de predicciones (`src/ui/pages/1_Predicciones.py`)
- [ ] Conectar `src/models/predictor.py` con scikit-learn / xgboost y guardarlo con `joblib`
- [ ] Añadir tests con `pytest`
