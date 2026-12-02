"""Herramientas del Coordinador: la interfaz con la coordinación de distribución (la persona que aprueba).

La única acción que escribe salidas (inventario, órdenes de ruta, avisos) es `ejecutar_plan_aprobado`,
envuelta en FunctionTool(require_confirmation=True): ADK pide confirmación a la persona y la función
no corre hasta que la aprueba. Si la persona rechaza, no se escribe nada.
"""
from datetime import datetime

from google.adk.tools import FunctionTool, ToolContext

from ..ejecucion import Aprobacion, ejecutar_plan
from .asignador import CLAVE_PROPUESTA, datos_actuales
from ..reglas import verificar_plan


def ver_plan_actual(tool_context: ToolContext) -> dict:
    """Muestra el plan propuesto (lotes, destinos, kilos, vehículo, orden y razón), el resultado de la
    verificación, las decisiones de criterio del Asignador y la bitácora de qué agente usó qué herramienta."""
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    if not plan:
        return {"error": "No hay plan. Primero genera el plan del día con planeacion_diaria."}
    hoy, inv, ins, fl, ent = datos_actuales()
    r = verificar_plan(plan, hoy, inv, ins, fl, ent)
    return {
        "asignaciones": [{"indice": n, "vehiculo": a["vehiculo_id"], "parada": a.get("orden_parada"),
                          "lote": a["lote_id"], "producto": a.get("producto"), "kg": a["kg"],
                          "institucion": a.get("institucion", a["institucion_id"]), "razon": a.get("razon")}
                         for n, a in enumerate(plan)],
        "cumple_reglas": r["aprobado"], "violaciones": r["violaciones"][:10], "advertencias": r["advertencias"],
        "resumen": r["resumen"],
        "verificado_por_agente_verificador": bool(tool_context.state.get("plan_verificado")),
        "decisiones_asignador": tool_context.state.get("decisiones_asignador", ""),
        "bitacora_agentes": tool_context.state.get("bitacora", [])[-30:],
    }


def editar_plan(indice: int, nuevo_kg: float, motivo: str, tool_context: ToolContext) -> dict:
    """Aplica una edición que pidió la coordinación humana: cambia los kilos de una asignación,
    o la quita si nuevo_kg es 0. Después vuelve a verificar las reglas."""
    plan = [dict(a) for a in (tool_context.state.get(CLAVE_PROPUESTA) or [])]
    if not 0 <= indice < len(plan):
        return {"error": "índice fuera de rango"}
    if nuevo_kg <= 0:
        quitada = plan.pop(indice)
        cambio = {"quitada": quitada}
    else:
        plan[indice]["kg"] = round(nuevo_kg, 1)
        plan[indice]["razon"] = f"{plan[indice].get('razon', '')}; editado por la coordinación: {motivo}"
        cambio = {"modificada": plan[indice]}
    tool_context.state[CLAVE_PROPUESTA] = plan
    hoy, inv, ins, fl, ent = datos_actuales()
    r = verificar_plan(plan, hoy, inv, ins, fl, ent)
    return {**cambio, "cumple_reglas": r["aprobado"], "violaciones": r["violaciones"][:5], "resumen": r["resumen"]}


def ejecutar_plan_aprobado(aprobado_por: str, comentario: str, tool_context: ToolContext) -> dict:
    """ACCIÓN QUE ESCRIBE: registra las salidas de inventario, crea las órdenes de ruta y genera los
    avisos de entrega del plan actual. Requiere la confirmación explícita de la coordinación de
    distribución (ADK la pide antes de ejecutar). Sólo llámala cuando la persona diga que aprueba.

    Args:
        aprobado_por: nombre de la persona de la coordinación que aprueba.
        comentario: comentario de la aprobación (puede ir vacío).
    """
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    if not plan:
        return {"error": "No hay plan que ejecutar."}
    if not aprobado_por.strip():
        return {"error": "Falta el nombre de quien aprueba."}
    try:
        res = ejecutar_plan(plan, Aprobacion(aprobado_por, comentario, datetime.now().isoformat(timespec="seconds")))
    except (PermissionError, ValueError) as e:
        return {"error": str(e)}
    tool_context.state["plan_ejecutado"] = res
    tool_context.state[CLAVE_PROPUESTA] = []
    return {"ok": True, **res}


herramienta_ejecutar = FunctionTool(ejecutar_plan_aprobado, require_confirmation=True)

HERRAMIENTAS = [ver_plan_actual, editar_plan, herramienta_ejecutar]
