"""Callbacks de observabilidad: tokens por agente y bitácora de qué agente usó qué herramienta.

- registrar_uso (after_model_callback): guarda tokens de entrada/salida de cada llamada al modelo
  en USO_MODELO (lo leen los evals para medir costo por agente).
- registrar_herramienta (after_tool_callback): agrega a state["bitacora"] cada herramienta usada,
  para que la coordinación vea qué agente hizo qué, aun cuando un agente corre como herramienta.
"""
import time

USO_MODELO: list[dict] = []


def registrar_uso(callback_context, llm_response):
    u = getattr(llm_response, "usage_metadata", None)
    if u is None:
        return None
    USO_MODELO.append({
        "agente": callback_context.agent_name,
        "entrada": u.prompt_token_count or 0,
        "salida": (u.candidates_token_count or 0) + (getattr(u, "thoughts_token_count", 0) or 0),
        "t": time.time(),
    })
    return None


def registrar_herramienta(tool, args, tool_context, tool_response):
    bitacora = list(tool_context.state.get("bitacora") or [])
    resumen_args = {k: (v if len(str(v)) < 80 else str(v)[:77] + "...") for k, v in (args or {}).items()}
    bitacora.append({"agente": tool_context.agent_name, "herramienta": tool.name, "args": resumen_args})
    tool_context.state["bitacora"] = bitacora[-60:]
    return None
