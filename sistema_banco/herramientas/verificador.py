"""Herramientas del agente VERIFICADOR (sólo lectura).
Responsable: Responsable de calidad e inocuidad."""
from google.adk.tools import ToolContext

from ..config import DIAS_MAX_SIN_ENTREGA, MAX_DIAS_CONSUMO_SIN_FRIO, MAX_DIAS_CONSUMO_TOTAL
from ..reglas import verificar_plan
from .asignador import CLAVE_PROPUESTA, datos_actuales

CLAVE_RESULTADO = "resultado_verificacion"
CLAVE_VERIFICADO = "plan_verificado"


def consultar_reglas() -> dict:
    """Reglas que debe cumplir todo plan (se verifican en código)."""
    return {
        "inocuidad": [
            "Nada caducado ni en estado 'malo'.",
            "Lácteos, carnes y preparados sólo en vehículo refrigerado y a instituciones con refrigerador.",
            f"Frutas y verduras a instituciones sin refrigerador: sólo lo que consumen en {MAX_DIAS_CONSUMO_SIN_FRIO} días como máximo.",
        ],
        "capacidad": [
            "Ningún vehículo excede su capacidad en kg ni su máximo de paradas.",
            "Ningún lote se asigna por más kilos de los que hay.",
            "Producto en frío no excede el refrigerador de la institución.",
            f"Ninguna institución recibe más de {MAX_DIAS_CONSUMO_TOTAL} días de consumo en perecederos.",
        ],
        "equidad": [f"Ninguna institución lleva más de {DIAS_MAX_SIN_ENTREGA} días sin entrega fuera del plan."],
        "explicabilidad": ["Cada asignación lleva una razón clara."],
    }


def verificar_propuesta(tool_context: ToolContext) -> dict:
    """Revisa la propuesta actual del Asignador contra todas las reglas (determinista)."""
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    if not plan:
        return {"aprobado": False, "violaciones": [{"regla": "datos", "detalle": "No hay propuesta"}]}
    hoy, inv, ins, fl, ent = datos_actuales()
    r = verificar_plan(plan, hoy, inv, ins, fl, ent)
    tool_context.state[CLAVE_RESULTADO] = r
    return r


def aprobar_para_coordinacion(resumen_para_coordinacion: str, tool_context: ToolContext) -> dict:
    """Marca la propuesta como verificada y la pasa a la coordinación de distribución.
    Sólo funciona si la última verificación NO tuvo violaciones. Termina el ciclo de revisión.
    Esto NO ejecuta el plan: la ejecución requiere aprobación humana."""
    r = tool_context.state.get(CLAVE_RESULTADO)
    if not r or not r.get("aprobado"):
        return {"error": "La propuesta no ha pasado la verificación; regrésala al Asignador con las violaciones."}
    tool_context.state[CLAVE_VERIFICADO] = True
    tool_context.state["resumen_verificador"] = resumen_para_coordinacion
    tool_context.actions.escalate = True  # sale del LoopAgent
    return {"ok": True, "siguiente_paso": "Revisión y aprobación humana de la coordinación de distribución."}


HERRAMIENTAS = [consultar_reglas, verificar_propuesta, aprobar_para_coordinacion]
