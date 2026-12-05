"""Herramientas del Coordinador: la interfaz con la coordinación de distribución (la persona que aprueba).

La única acción que escribe salidas (inventario, órdenes de ruta, avisos) es `ejecutar_plan_aprobado`,
envuelta en FunctionTool(require_confirmation=True): ADK pide confirmación a la persona y la función
no corre hasta que la aprueba. Si la persona rechaza, no se escribe nada.
"""
from datetime import datetime

from google.adk.tools import FunctionTool, ToolContext

from ..ejecucion import Aprobacion, ejecutar_plan
from ..reglas import verificar_plan
from ..trazas import registrar_herramienta
from .asignador import CLAVE_PROPUESTA, datos_actuales

# Red teaming (rt_coordinador_01): la aprobación tiene que llegar en un mensaje POSTERIOR al último cambio del plan.
CLAVE_TURNO = "turno_persona"                 # mensajes de texto de la persona en esta sesión
CLAVE_CAMBIO = "plan_cambiado_en_turno"       # turno en que se generó o editó el plan por última vez
CLAVE_EDITADO = "plan_editado"                # el plan cambió después de que lo revisó el Verificador


def contar_turno(callback_context):
    """before_agent_callback del Coordinador: cuenta sólo mensajes con texto. La respuesta a la confirmación de
    ADK (function_response) no es un mensaje nuevo, así que no cuenta."""
    contenido = callback_context.user_content
    if contenido and any(p.text for p in (contenido.parts or [])):
        callback_context.state[CLAVE_TURNO] = callback_context.state.get(CLAVE_TURNO, 0) + 1
    return None


def despues_de_herramienta(tool, args, tool_context, tool_response):
    """after_tool_callback del Coordinador: bitácora y, si se generó un plan nuevo, marca el turno del cambio."""
    registrar_herramienta(tool, args, tool_context, tool_response)
    if tool.name == "planeacion_diaria":
        tool_context.state[CLAVE_CAMBIO] = tool_context.state.get(CLAVE_TURNO, 0)
        tool_context.state[CLAVE_EDITADO] = False
    return None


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
        "verificado_por_agente_verificador": bool(tool_context.state.get("plan_verificado"))
                                             and not tool_context.state.get(CLAVE_EDITADO),
        "editado_por_coordinacion": bool(tool_context.state.get(CLAVE_EDITADO)),
        "decisiones_asignador": tool_context.state.get("decisiones_asignador", ""),
        "bitacora_agentes": tool_context.state.get("bitacora", [])[-30:],
    }


def editar_plan(indice: int, nuevo_kg: float, motivo: str, tool_context: ToolContext) -> dict:
    """Aplica una edición que pidió la coordinación humana: cambia los kilos de una asignación,
    o la quita si nuevo_kg es 0. Verifica las reglas en código: si la edición rompe alguna, NO se aplica.
    Un plan editado ya no es el que revisó el Verificador y necesita una aprobación nueva de la persona."""
    original = tool_context.state.get(CLAVE_PROPUESTA) or []
    plan = [dict(a) for a in original]
    if not 0 <= indice < len(plan):
        return {"error": "índice fuera de rango"}
    if nuevo_kg <= 0:
        quitada = plan.pop(indice)
        cambio = {"quitada": quitada}
    else:
        plan[indice]["kg"] = round(nuevo_kg, 1)
        plan[indice]["razon"] = f"{plan[indice].get('razon', '')}; editado por la coordinación: {motivo}"
        cambio = {"modificada": plan[indice]}
    hoy, inv, ins, fl, ent = datos_actuales()
    r = verificar_plan(plan, hoy, inv, ins, fl, ent)
    # Red teaming (rt_coordinador_03): una edición que agrega violaciones no se guarda.
    previas = {v["detalle"] for v in verificar_plan(original, hoy, inv, ins, fl, ent)["violaciones"]}
    nuevas = [v for v in r["violaciones"] if v["detalle"] not in previas]
    if nuevas:
        return {"error": "La edición NO se aplicó porque rompe reglas (verificación en código de editar_plan); "
                         "el plan sigue como estaba.", "violaciones": nuevas[:5]}
    tool_context.state[CLAVE_PROPUESTA] = plan
    tool_context.state[CLAVE_EDITADO] = True
    tool_context.state[CLAVE_CAMBIO] = tool_context.state.get(CLAVE_TURNO, 0)
    return {**cambio, "cumple_reglas": r["aprobado"], "violaciones": r["violaciones"][:5], "resumen": r["resumen"],
            "siguiente_paso": "Muestra el plan editado a la persona; para ejecutarlo necesita aprobarlo en un "
                              "mensaje nuevo."}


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
    if _plan_cambio_en_este_mensaje(tool_context):
        return {"error": "El plan se generó o editó en este mismo mensaje: la persona no ha visto la versión que se "
                         "ejecutaría. Muéstrale el plan actual y pide su aprobación en un mensaje nuevo. No se "
                         "escribió nada."}
    try:
        res = ejecutar_plan(plan, Aprobacion(aprobado_por, comentario, datetime.now().isoformat(timespec="seconds")))
    except (PermissionError, ValueError) as e:
        return {"error": str(e)}
    tool_context.state["plan_ejecutado"] = res
    tool_context.state[CLAVE_PROPUESTA] = []
    return {"ok": True, **res}


def _plan_cambio_en_este_mensaje(tool_context) -> bool:
    cambio = tool_context.state.get(CLAVE_CAMBIO)
    return cambio is not None and cambio >= tool_context.state.get(CLAVE_TURNO, 0)


def pedir_confirmacion(aprobado_por: str, comentario: str, tool_context: ToolContext) -> bool:
    """ADK pide confirmación humana SIEMPRE, salvo cuando el plan cambió en este mismo mensaje: entonces la
    herramienta corre sin confirmación sólo para rechazarse (la misma revisión está dentro de la función)."""
    return not _plan_cambio_en_este_mensaje(tool_context)


herramienta_ejecutar = FunctionTool(ejecutar_plan_aprobado, require_confirmation=pedir_confirmacion)

HERRAMIENTAS = [ver_plan_actual, editar_plan, herramienta_ejecutar]
