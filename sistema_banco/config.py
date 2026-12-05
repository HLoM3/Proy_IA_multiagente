"""Configuración: rutas, fecha de simulación y modelo/API key por agente."""
import json
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

DIR_DATOS = RAIZ / "datos"
DIR_SALIDAS = RAIZ / "salidas"

MODELO_DEFAULT = os.getenv("MODELO_GEMINI", "gemini-3.5-flash")

# Reglas de negocio (parte determinista)
DIAS_MAX_SIN_ENTREGA = 14          # equidad: ninguna institución > 2 semanas sin entrega
DIAS_HORIZONTE_URGENTE = 5         # lotes que entran al plan del día
MAX_DIAS_CONSUMO_SIN_FRIO = 2      # sin refrigerador: sólo lo que consumen en <= 2 días
MAX_DIAS_CONSUMO_TOTAL = 5         # no saturar a una institución con más de 5 días de consumo
MAX_KG_LOTE = 5000                 # red teaming: ningún lote registrado puede pasar de 5 t (más que la flota en un día)


def fecha_hoy() -> date:
    """Fecha de simulación: FECHA_SIMULACION en .env o la que dejó el generador de datos."""
    if os.getenv("FECHA_SIMULACION"):
        return date.fromisoformat(os.environ["FECHA_SIMULACION"])
    meta = DIR_DATOS / "meta.json"
    if meta.exists():
        return date.fromisoformat(json.loads(meta.read_text(encoding="utf-8"))["hoy"])
    return date.today()


def modelo_para(agente: str):
    """Devuelve el modelo del agente usando su propia API key si existe.

    GOOGLE_API_KEY_<AGENTE> y MODELO_<AGENTE> son opcionales; si no están,
    se usan GOOGLE_API_KEY y MODELO_GEMINI.
    """
    agente = agente.upper()
    nombre_modelo = os.getenv(f"MODELO_{agente}") or MODELO_DEFAULT
    llave = os.getenv(f"GOOGLE_API_KEY_{agente}") or os.getenv("GOOGLE_API_KEY")
    if not llave:
        return nombre_modelo
    from google import genai
    from google.adk.models import Gemini
    from google.genai import types

    cliente = genai.Client(
        api_key=llave,
        http_options=types.HttpOptions(
            retry_options=types.HttpRetryOptions(attempts=4, initial_delay=2.0)
        ),
    )
    return Gemini(model=nombre_modelo, client=cliente)
