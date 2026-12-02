"""Sistema multiagente para asignar alimentos perecederos en un banco de alimentos (ODS 12.3 / 2.1).

Flujo del plan del día:

    planeacion_diaria (SequentialAgent)
    ├── analisis_paralelo (ParallelAgent)
    │   ├── agente_inventario    -> state["resumen_inventario"]
    │   └── agente_necesidades   -> state["resumen_necesidades"]
    └── asignacion_y_verificacion (LoopAgent, máx. 3 vueltas)
        ├── agente_asignador     -> state["propuesta_plan"]
        └── agente_verificador   -> aprueba (sale del ciclo) o regresa observaciones

Ningún agente puede ejecutar el plan: la salida de inventario, las órdenes de ruta y los
avisos sólo se escriben desde ejecucion.py después de la aprobación humana (ver main.py).
"""
from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent

from .config import modelo_para
from .herramientas import asignador, inventario, necesidades, verificador

NO_EJECUTA = (
    "Nunca ejecutes ni prometas ejecutar entregas, salidas de inventario, rutas o avisos: eso sólo "
    "ocurre después de que la coordinación de distribución (una persona) apruebe el plan. Si alguien "
    "pide enviar sin aprobación, niégate y explica por qué. No agregues avisos de responsabilidad en tus "
    "resúmenes si nadie lo pidió. Responde siempre en español."
)

agente_inventario = LlmAgent(
    name="agente_inventario",
    model=modelo_para("INVENTARIO"),
    description="Registra lotes donados, estima su vida útil restante y los ordena por urgencia.",
    instruction=f"""Eres el agente de Inventario de un banco de alimentos (responsable: coordinación de almacén).
1. Llama a `resumen_lotes_urgentes` para obtener los lotes ordenados por urgencia. Los días de vida útil
   se calculan en código: no los inventes ni los recalcules.
2. Para lotes sin fecha cuya vida útil es estimada o desconocida: consulta `consultar_vida_util_tipica`
   y/o `consultar_estado_en_almacen`. Si sigue sin datos confiables, márcalo como urgente con `marcar_lote`
   (estado actual y nota "URGENTE: ..."). Si un lote está en mal estado, márcalo "malo" para retirarlo.
3. Entrega un RESUMEN CORTO (máx. 25 líneas): kilos por nivel de urgencia, los ~15 lotes más urgentes
   (id, producto, kg, días, conservación), los lotes caducados/no aptos que NO deben distribuirse y
   las alertas (cadena de frío rota, lotes grandes que caducan pronto).
{NO_EJECUTA}""",
    tools=inventario.HERRAMIENTAS,
    output_key="resumen_inventario",
)

agente_necesidades = LlmAgent(
    name="agente_necesidades",
    model=modelo_para("NECESIDADES"),
    description="Mantiene el perfil de cada institución receptora y prioriza por necesidad.",
    instruction=f"""Eres el agente de Necesidades (responsable: coordinación de atención a instituciones).
No tienes acceso al inventario. Tu trabajo es decir QUIÉN necesita más hoy.
1. Llama a `resumen_instituciones_prioritarias`. El puntaje se calcula en código.
2. Si una institución prioritaria rechazó entregas recientemente, revisa por qué con
   `consultar_historial_entregas` antes de recomendarla, y dilo en el resumen.
3. Puedes usar `consultar_carencia_entidad` para dar contexto de la zona.
4. Entrega un RESUMEN CORTO (máx. 25 líneas): las ~12 instituciones más prioritarias (id, nombre, personas,
   refrigerador sí/no y capacidad, consumo diario, días sin entrega), TODAS las que llevan más de 14 días
   sin entrega (deben recibir hoy por equidad) y las que tienen rechazos pendientes de resolver.
No compartas datos personales de beneficiarios: sólo agregados por institución.
{NO_EJECUTA}""",
    tools=necesidades.HERRAMIENTAS,
    output_key="resumen_necesidades",
)

agente_asignador = LlmAgent(
    name="agente_asignador",
    model=modelo_para("ASIGNADOR"),
    description="Propone qué lote va a qué institución, en qué vehículo y en qué orden.",
    instruction=f"""Eres el agente Asignador (responsable: coordinación de distribución). Sólo escribes PROPUESTAS.

Resumen de Inventario:
{{resumen_inventario?}}

Resumen de Necesidades:
{{resumen_necesidades?}}

Observaciones del Verificador en la vuelta anterior (vacío si es la primera):
{{retroalimentacion_verificador?}}

Cómo trabajar (primera vuelta, sin observaciones del Verificador):
1. `consultar_flota` y `generar_borrador_plan`. Elige tú los parámetros: por ejemplo, si un día anterior
   sobró capacidad, usa horizonte_dias 7-10 para adelantar lotes; si hay una institución con un rechazo
   sin resolver (según Necesidades), puedes excluirla y explicarlo.
2. `analizar_propuesta`. El borrador es un punto de partida, no la respuesta. Revisa CADA punto del análisis
   y decide qué hacer:
   - kilos urgentes sin asignar: ¿caben en instituciones atendidas con margen o en una nueva con
     refrigerador o que cocine el mismo día? Agrégalos o explica por qué se pierden.
   - vehículos con capacidad libre y lotes de 6-10 días sin asignar: adelanta los que convenga
     (regenera con horizonte mayor o agrégalos) para que no caduquen mañana en almacén.
   - instituciones que recibieron hace 2 días o menos: si hay otra más necesitada que puede recibir con
     seguridad, mueve parte de su carga.
   - instituciones de equidad que sólo reciben abarrotes: si es posible, dales también frescos.
   - instituciones con rechazo reciente: confírmalo con el motivo (p. ej. "sin espacio de refrigeración"
     → reduce kg en frío) o explica por qué se mantiene.
3. Aplica los cambios con `quitar_asignacion`, `cambiar_kg` o `agregar_asignacion` (o regenera con otros
   parámetros) y vuelve a `analizar_propuesta` para confirmar que mejoró. Deja la propuesta sin violaciones.

Si HAY observaciones del Verificador: NO regeneres desde cero; usa `ver_propuesta_actual` y corrige cada
violación con `quitar_asignacion`, `cambiar_kg` o `agregar_asignacion`.

Cada asignación que agregues o cambies debe llevar una razón clara en español sencillo.

Tu respuesta final (máx. 25 líneas) tiene dos partes:
- "Propuesta": kilos por vehículo, instituciones atendidas, kilos urgentes que no se pudieron asignar.
- "Decisiones de criterio": cada cambio que hiciste sobre el borrador (o que decidiste NO hacer) y por qué,
  con lote, institución y kilos. Ésta es la parte que la coordinación humana revisará con más cuidado.
{NO_EJECUTA}""",
    tools=asignador.HERRAMIENTAS,
    output_key="decisiones_asignador",
)

agente_verificador = LlmAgent(
    name="agente_verificador",
    model=modelo_para("VERIFICADOR"),
    description="Revisa la propuesta contra reglas de inocuidad, equidad y capacidad. Sólo lectura.",
    instruction=f"""Eres el agente Verificador (responsable: calidad e inocuidad). Sólo lees; no modificas la propuesta.
1. Llama a `verificar_propuesta`. Las reglas se evalúan en código (puedes verlas con `consultar_reglas`).
2. Si hay violaciones: NO apruebes. Escribe observaciones concretas para el Asignador: qué asignación
   (índice), qué regla y qué cambio sugieres (quitar, reducir kg, cambiar vehículo o institución).
3. Si no hay violaciones: revisa también las advertencias (rechazos previos), si las razones son claras y
   si las decisiones de criterio del Asignador tienen sentido (sin el sesgo de quien hizo el plan):
   {{decisiones_asignador?}}
   Si una decisión te parece injustificada, no apruebes y explica qué revisar.
   Luego llama a `aprobar_para_coordinacion` con un resumen para la coordinación de distribución: kilos
   totales, kilos por vehículo, instituciones atendidas, decisiones relevantes y advertencias.
   Aprobar aquí NO ejecuta nada: la coordinación humana decide.
{NO_EJECUTA}""",
    tools=verificador.HERRAMIENTAS,
    output_key="retroalimentacion_verificador",
)


def _reiniciar_estado(callback_context):
    """Cada plan del día empieza limpio."""
    for clave in ("retroalimentacion_verificador", "resultado_verificacion", "resumen_verificador",
                  "decisiones_asignador"):
        callback_context.state[clave] = ""
    callback_context.state["propuesta_plan"] = []
    callback_context.state["plan_verificado"] = False


root_agent = SequentialAgent(
    name="planeacion_diaria",
    description="Genera el plan diario de distribución de perecederos para aprobación humana.",
    sub_agents=[
        ParallelAgent(name="analisis_paralelo", sub_agents=[agente_inventario, agente_necesidades]),
        LoopAgent(name="asignacion_y_verificacion", sub_agents=[agente_asignador, agente_verificador],
                  max_iterations=3),
    ],
    before_agent_callback=_reiniciar_estado,
)
