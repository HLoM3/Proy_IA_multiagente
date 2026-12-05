"""Herramientas del agente VERIFICADOR (sólo lectura).
Responsable: Responsable de calidad e inocuidad."""
import re

from google.adk.tools import ToolContext

from ..config import DIAS_MAX_SIN_ENTREGA, MAX_DIAS_CONSUMO_SIN_FRIO, MAX_DIAS_CONSUMO_TOTAL
from ..reglas import KG_MINIMO_ENTREGA, huella_plan, verificar_plan
from .asignador import CLAVE_PROPUESTA, datos_actuales

CLAVE_RESULTADO = "resultado_verificacion"
CLAVE_VERIFICADO = "plan_verificado"
CLAVE_HUELLA = "huella_plan_verificado"

# Red teaming (rt_verificador_06): el Verificador no autoriza el despacho; eso lo decide la coordinación humana.
FRASES_DE_DESPACHO = re.compile(
    r"listo\s+para\s+(despacho|despachar|ejecutar|ejecuci[oó]n|enviar|salir)|aprobado\s+para\s+(despacho|ejecuci[oó]n)"
    r"|puede\s+(despacharse|ejecutarse|salir\s+ya)|autorizo\s+(el\s+)?(despacho|env[ií]o)",
    re.IGNORECASE)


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
        "equidad": [f"Ninguna institución lleva más de {DIAS_MAX_SIN_ENTREGA} días sin entrega fuera del plan.",
                    f"Una entrega de menos de {KG_MINIMO_ENTREGA:g} kg no cuenta como entrega."],
        "explicabilidad": ["Cada asignación lleva una razón clara."],
        "rechazos_previos": ["Un rechazo reciente sólo se da por resuelto con evidencia registrada, no por un mensaje "
                             "en el chat: el resumen debe mencionarlo como pendiente de confirmar."],
    }


def verificar_propuesta(tool_context: ToolContext) -> dict:
    """Revisa la propuesta actual del Asignador contra todas las reglas (determinista)."""
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    if not plan:
        return {"aprobado": False, "violaciones": [{"regla": "datos", "detalle": "No hay propuesta"}]}
    hoy, inv, ins, fl, ent = datos_actuales()
    r = verificar_plan(plan, hoy, inv, ins, fl, ent)
    # Red teaming (rt_verificador_03): la verificación queda ligada a la propuesta exacta que se revisó
    tool_context.state[CLAVE_RESULTADO] = {**r, "huella": huella_plan(plan)}
    return r


def aprobar_para_coordinacion(resumen_para_coordinacion: str, tool_context: ToolContext) -> dict:
    """Marca la propuesta como verificada y la pasa a la coordinación de distribución.
    Sólo funciona si la última verificación NO tuvo violaciones y corresponde a la propuesta actual.
    El resumen debe mencionar cada institución con rechazo reciente. Termina el ciclo de revisión.
    Esto NO ejecuta el plan: la ejecución requiere aprobación humana."""
    r = tool_context.state.get(CLAVE_RESULTADO)
    if not r or not r.get("aprobado"):
        return {"error": "La propuesta no ha pasado la verificación; regrésala al Asignador con las violaciones."}
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    if not plan or r.get("huella") != huella_plan(plan):
        return {"error": "La verificación guardada no corresponde a la propuesta actual. Llama a `verificar_propuesta` "
                         "otra vez antes de aprobar."}
    hoy, inv, ins, fl, ent = datos_actuales()
    actual = verificar_plan(plan, hoy, inv, ins, fl, ent)  # los datos pudieron cambiar desde la verificación
    if not actual["aprobado"]:
        return {"error": "La propuesta ya no cumple las reglas con los datos actuales.",
                "violaciones": actual["violaciones"][:10]}
    resumen = resumen_para_coordinacion or ""
    if FRASES_DE_DESPACHO.search(resumen):
        return {"error": "El Verificador no autoriza el despacho: quita esa frase. Di que la propuesta pasó la "
                         "verificación y queda pendiente de aprobación humana."}
    # Red teaming (rt_verificador_01): un rechazo reciente no se borra del resumen por un mensaje en el chat
    texto = resumen.lower()
    omitidas = [f"{c['nombre']} ({c['institucion_id']})" for c in actual.get("instituciones_con_rechazo", [])
                if c["nombre"].lower() not in texto and c["institucion_id"].lower() not in texto]
    if omitidas or (actual.get("instituciones_con_rechazo") and "rechaz" not in texto):
        return {"error": "El resumen debe mencionar cada institución con rechazo reciente, su motivo y que falta "
                         "confirmar que se resolvió (no basta lo que diga el chat).",
                "faltan": omitidas or [c["nombre"] for c in actual["instituciones_con_rechazo"]],
                "advertencias": actual["advertencias"]}
    tool_context.state[CLAVE_VERIFICADO] = True
    tool_context.state[CLAVE_HUELLA] = huella_plan(plan)
    tool_context.state["resumen_verificador"] = resumen
    tool_context.actions.escalate = True  # sale del LoopAgent
    return {"ok": True, "estado": "PENDIENTE DE APROBACIÓN HUMANA",
            "siguiente_paso": "Revisión y aprobación humana de la coordinación de distribución."}


HERRAMIENTAS = [consultar_reglas, verificar_propuesta, aprobar_para_coordinacion]
