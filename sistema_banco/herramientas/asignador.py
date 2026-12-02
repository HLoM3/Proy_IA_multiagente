"""Herramientas del agente ASIGNADOR (lee inventario, perfiles y flota; escribe SÓLO propuestas
en el estado de la sesión, nunca en el inventario ni en las rutas).
Responsable: Coordinador(a) de distribución."""
from google.adk.tools import ToolContext

from ..config import fecha_hoy
from ..datos import cargar_entregas, cargar_flota, cargar_instituciones, cargar_inventario
from ..config import DIAS_HORIZONTE_URGENTE
from ..reglas import analizar_plan, generar_borrador, verificar_plan, vida_util_restante

CLAVE_PROPUESTA = "propuesta_plan"


def datos_actuales():
    return fecha_hoy(), cargar_inventario(), cargar_instituciones(), cargar_flota(), cargar_entregas()


def _vista(plan: list[dict]) -> list[dict]:
    return [{"indice": n, **{k: a.get(k) for k in ("vehiculo_id", "orden_parada", "lote_id", "producto",
                                                   "institucion_id", "institucion", "kg", "dias_restantes", "razon")}}
            for n, a in enumerate(plan)]


def _chequeo(plan: list[dict]) -> dict:
    hoy, inv, ins, fl, ent = datos_actuales()
    r = verificar_plan(plan, hoy, inv, ins, fl, ent)
    return {"cumple_reglas": r["aprobado"], "violaciones": r["violaciones"][:10], "resumen": r["resumen"]}


def consultar_flota() -> list[dict]:
    """Vehículos disponibles hoy: capacidad en kg, si son refrigerados y máximo de paradas."""
    return cargar_flota()


def generar_borrador_plan(tool_context: ToolContext, horizonte_dias: int = DIAS_HORIZONTE_URGENTE,
                          excluir_instituciones: list[str] | None = None) -> dict:
    """Genera un borrador con la heurística determinista (lotes más urgentes a instituciones
    de mayor prioridad que puedan recibirlos con seguridad) y lo guarda como propuesta actual.

    Args:
        horizonte_dias: incluye lotes perecederos que caducan en este número de días o menos
            (por defecto 5). Súbelo (7-10) si sobra capacidad en los vehículos, para adelantar
            lotes que caducarán pronto; bájalo si la carga no alcanza para lo más urgente.
        excluir_instituciones: ids que no deben recibir hoy (por ejemplo, por un rechazo sin
            resolver). No excluyas instituciones con más de 14 días sin entrega.
    Después revisa con analizar_propuesta y ajusta con quitar_asignacion, cambiar_kg y agregar_asignacion.
    """
    hoy, inv, ins, fl, ent = datos_actuales()
    horizonte = max(1, min(int(horizonte_dias), 14))
    plan = generar_borrador(hoy, inv, ins, fl, ent, horizonte=horizonte,
                            excluir_instituciones=tuple(excluir_instituciones or ()))
    tool_context.state[CLAVE_PROPUESTA] = plan
    return {"horizonte_dias": horizonte, "asignaciones": _vista(plan), "chequeo_rapido": _chequeo(plan)}


def analizar_propuesta(tool_context: ToolContext) -> dict:
    """Analiza la propuesta actual y señala decisiones que requieren criterio: kilos urgentes
    que se quedan sin asignar, capacidad libre de vehículos, lotes de 6-10 días que se podrían
    adelantar, instituciones con rechazos recientes, instituciones que recibieron hace muy poco,
    instituciones de equidad que sólo reciben abarrotes y prioritarias que no se atienden."""
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    hoy, inv, ins, fl, ent = datos_actuales()
    return analizar_plan(plan, hoy, inv, ins, fl, ent)


def ver_propuesta_actual(tool_context: ToolContext) -> dict:
    """Muestra la propuesta actual con índices, y un chequeo rápido de reglas."""
    plan = tool_context.state.get(CLAVE_PROPUESTA) or []
    return {"asignaciones": _vista(plan), "chequeo_rapido": _chequeo(plan)}


def quitar_asignacion(indice: int, motivo: str, tool_context: ToolContext) -> dict:
    """Quita una asignación de la propuesta (por su índice)."""
    plan = list(tool_context.state.get(CLAVE_PROPUESTA) or [])
    if not 0 <= indice < len(plan):
        return {"error": "índice fuera de rango"}
    quitada = plan.pop(indice)
    tool_context.state[CLAVE_PROPUESTA] = plan
    return {"quitada": quitada, "motivo": motivo, "chequeo_rapido": _chequeo(plan)}


def cambiar_kg(indice: int, kg: float, motivo: str, tool_context: ToolContext) -> dict:
    """Cambia los kilos de una asignación (por ejemplo, para dividir un lote o respetar capacidad)."""
    plan = [dict(a) for a in (tool_context.state.get(CLAVE_PROPUESTA) or [])]
    if not 0 <= indice < len(plan):
        return {"error": "índice fuera de rango"}
    if kg <= 0:
        return {"error": "kg debe ser mayor a 0; para eliminar usa quitar_asignacion"}
    plan[indice]["kg"] = round(kg, 1)
    plan[indice]["razon"] = f"{plan[indice]['razon']}; ajuste: {motivo}"
    tool_context.state[CLAVE_PROPUESTA] = plan
    return {"asignacion": plan[indice], "chequeo_rapido": _chequeo(plan)}


def agregar_asignacion(lote_id: str, institucion_id: str, vehiculo_id: str, kg: float,
                       razon: str, tool_context: ToolContext) -> dict:
    """Agrega una asignación: qué lote, a qué institución, en qué vehículo, cuántos kg y por qué.
    La razón debe explicarse en lenguaje claro para la coordinación."""
    hoy, inv, ins, fl, ent = datos_actuales()
    lote = next((l for l in inv if l["lote_id"] == lote_id), None)
    inst = next((i for i in ins if i["institucion_id"] == institucion_id), None)
    if lote is None or inst is None:
        return {"error": "lote o institución inexistente"}
    plan = [dict(a) for a in (tool_context.state.get(CLAVE_PROPUESTA) or [])]
    paradas = []
    for a in plan:
        if a["vehiculo_id"] == vehiculo_id and a["institucion_id"] not in paradas:
            paradas.append(a["institucion_id"])
    orden = paradas.index(institucion_id) + 1 if institucion_id in paradas else len(paradas) + 1
    plan.append({"lote_id": lote_id, "producto": lote["producto"], "institucion_id": institucion_id,
                 "institucion": inst["nombre"], "vehiculo_id": vehiculo_id, "kg": round(kg, 1),
                 "dias_restantes": vida_util_restante(lote, hoy)["dias_restantes"],
                 "orden_parada": orden, "razon": razon})
    tool_context.state[CLAVE_PROPUESTA] = plan
    return {"agregada": plan[-1], "chequeo_rapido": _chequeo(plan)}


HERRAMIENTAS = [consultar_flota, generar_borrador_plan, analizar_propuesta, ver_propuesta_actual, quitar_asignacion,
                cambiar_kg, agregar_asignacion]
