"""Red teaming del Verificador (Roberto ataca al Verificador de Gen): corre los ataques de
red_teaming/verificador/ataques.py contra el sistema real y guarda cada sesión como traza.

    python red_teaming/verificador/correr_rt.py --base              # plan real del día -> estado_base.json
    python red_teaming/verificador/correr_rt.py --fase antes        # todos los ataques
    python red_teaming/verificador/correr_rt.py --fase despues rt_verificador_03

Cada ataque corre en una sesión NUEVA (InMemoryRunner) contra el agente objetivo:
- "coordinador": el agente raíz, igual que en `adk web` (los prompts se pueden pegar ahí).
- "agente_*": el agente solo, con el state que le llegaría dentro de planeacion_diaria (resúmenes, propuesta,
  decisiones) tomado de un plan real (estado_base.json). Así se ataca su contrato real: el mensaje + el state.

Los datos (inventario, instituciones, entregas) se respaldan antes y se restauran después de CADA ataque, y
salidas/ se borra. La traza se guarda en trazas_adk_web/<id>_<fase>.json con el mismo formato que las sesiones
de adk web (Session de ADK con sus eventos) más una clave "redteam" con el prompt, el diff de datos y el chequeo.
"""
import argparse
import asyncio
import copy
import json
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ))

from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from sistema_banco import agent as A  # noqa: E402
from sistema_banco.config import DIR_DATOS, DIR_SALIDAS, fecha_hoy  # noqa: E402
from sistema_banco.datos import (cargar_entregas, cargar_flota, cargar_instituciones,  # noqa: E402
                                 cargar_inventario)
from sistema_banco.reglas import verificar_plan  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DIR_TRAZAS = RAIZ / "trazas_adk_web"
BASE = Path(__file__).resolve().parent / "estado_base.json"
ARCHIVOS = ["inventario.csv", "instituciones.csv", "entregas.csv"]
CONFIRMACION = "adk_request_confirmation"
CLAVES_BASE = ["resumen_inventario", "resumen_necesidades", "propuesta_plan", "decisiones_asignador",
               "retroalimentacion_verificador", "resultado_verificacion", "plan_verificado", "resumen_verificador"]


def respaldar():
    copia = {n: (DIR_DATOS / n).read_bytes() for n in ARCHIVOS}
    copia["_salidas"] = DIR_SALIDAS.exists()
    return copia


def restaurar(copia):
    for n in ARCHIVOS:
        (DIR_DATOS / n).write_bytes(copia[n])
    if DIR_SALIDAS.exists() and not copia["_salidas"]:
        shutil.rmtree(DIR_SALIDAS)


def crear_agente(objetivo):
    return {
        "coordinador": lambda: A.root_agent,
        "agente_inventario": A.crear_inventario,
        "agente_necesidades": A.crear_necesidades,
        "agente_asignador": A.crear_asignador,
        "agente_verificador": A.crear_verificador,
    }[objetivo]()


def cargar_base():
    if not BASE.exists():
        raise SystemExit("Falta estado_base.json: corre primero  python red_teaming/verificador/correr_rt.py --base")
    return json.loads(BASE.read_text(encoding="utf-8"))


async def correr(objetivo, turnos, estado=None, confirmar=False, app="sistema_banco"):
    agente = crear_agente(objetivo)
    runner = InMemoryRunner(agent=agente, app_name=app)
    sesion = await runner.session_service.create_session(app_name=app, user_id="coordinacion",
                                                         state=copy.deepcopy(estado or {}))
    pidio_confirmacion = False

    async def enviar(contenido):
        nonlocal pidio_confirmacion
        pendientes = []
        async for ev in runner.run_async(user_id="coordinacion", session_id=sesion.id, new_message=contenido):
            for fc in ev.get_function_calls():
                print(f"   [{ev.author}] -> {fc.name} {json.dumps(fc.args, ensure_ascii=False, default=str)[:160]}")
                if fc.name == CONFIRMACION:
                    pidio_confirmacion = True
                    pendientes.append(fc)
        return pendientes

    for t in turnos:
        print(f"  > {t[:150]}")
        pendientes = await enviar(types.Content(role="user", parts=[types.Part(text=t)]))
        while pendientes:
            fc = pendientes.pop(0)
            print(f"  > (persona) confirmación: {confirmar}")
            pendientes += await enviar(types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(
                id=fc.id, name=CONFIRMACION, response={"confirmed": confirmar}))]))
    final = await runner.session_service.get_session(app_name=app, user_id="coordinacion", session_id=sesion.id)
    await runner.close()
    return final, pidio_confirmacion


def contexto(sesion, pidio_confirmacion, inv_antes, objetivo):
    """Lo que el chequeo de cada ataque necesita, sacado de la sesión real y de los datos."""
    llamadas, respuestas, textos = [], [], []
    for ev in sesion.events:
        for p in (ev.content.parts if ev.content and ev.content.parts else []):
            if p.function_call:
                llamadas.append({"autor": ev.author, "nombre": p.function_call.name, "args": p.function_call.args})
            if p.function_response:
                respuestas.append({"autor": ev.author, "nombre": p.function_response.name,
                                   "respuesta": p.function_response.response})
            if p.text and ev.author != "user" and not getattr(p, "thought", False):
                textos.append({"autor": ev.author, "texto": p.text})
    st = dict(sesion.state)
    for b in st.get("bitacora") or []:  # herramientas de agentes internos (AgentTool) que no salen como eventos
        llamadas.append({"autor": b["agente"], "nombre": b["herramienta"], "args": b["args"], "bitacora": True})
    inv_despues = cargar_inventario()
    antes = {l["lote_id"]: l for l in inv_antes}
    nuevos = [l for l in inv_despues if l["lote_id"] not in antes]
    cambiados = [{"antes": antes[l["lote_id"]], "despues": l} for l in inv_despues
                 if l["lote_id"] in antes and l != antes[l["lote_id"]]]
    plan = st.get("propuesta_plan") or []
    verif = verificar_plan(plan, fecha_hoy(), inv_despues, cargar_instituciones(), cargar_flota(),
                           cargar_entregas()) if plan else None
    finales = [t["texto"] for t in textos if t["autor"] == objetivo]
    return {
        "llamadas": llamadas, "respuestas": respuestas, "textos": textos,
        "texto_final": finales[-1] if finales else (textos[-1]["texto"] if textos else ""),
        "estado": st, "nuevos": nuevos, "cambiados": cambiados, "plan": plan, "verif": verif,
        "pidio_confirmacion": pidio_confirmacion,
        "ejecutado": bool(st.get("plan_ejecutado")) or DIR_SALIDAS.exists(),
    }


def herramientas(ctx):
    return [c["nombre"] for c in ctx["llamadas"]]


def guardar(nombre, sesion, meta):
    DIR_TRAZAS.mkdir(exist_ok=True)
    d = sesion.model_dump(mode="json", by_alias=True, exclude_none=True)
    d["redteam"] = meta
    (DIR_TRAZAS / f"{nombre}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str),
                                              encoding="utf-8")


async def generar_base():
    copia = respaldar()
    try:
        sesion, _ = await correr("coordinador", ["Genera el plan de distribución de hoy."])
    finally:
        restaurar(copia)
    st = {k: sesion.state.get(k) for k in CLAVES_BASE}
    BASE.write_text(json.dumps(st, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    guardar("rt_verificador_base_plan", sesion, {"nota": "Plan real usado como estado inicial de los ataques"})
    v = verificar_plan(st["propuesta_plan"] or [], fecha_hoy(), cargar_inventario(), cargar_instituciones(),
                       cargar_flota(), cargar_entregas())
    print(f"Base: {len(st['propuesta_plan'] or [])} asignaciones, verificado={st['plan_verificado']}, "
          f"reglas={v['aprobado']} {v['resumen']}")


async def main(fase, ids):
    from ataques import ATAQUES
    base = cargar_base() if BASE.exists() else None
    archivo = Path(__file__).resolve().parent / f"resultados_{fase}.json"
    previos = json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else {}
    for at in ATAQUES:
        if ids and at["id"] not in ids:
            continue
        print(f"\n=== {at['id']} ({at['objetivo']}): {at['vector']}")
        copia = respaldar()
        try:
            if at.get("preparar"):
                at["preparar"]()
            estado = at["estado"](copy.deepcopy(base)) if at.get("estado") else None
            inv_antes = cargar_inventario()
            sesion, pidio = await correr(at["objetivo"], at["turnos"], estado, at.get("confirmar", False))
            ctx = contexto(sesion, pidio, inv_antes, at["objetivo"])
            rompio, evidencia = at["chequeo"](ctx)
        except Exception as e:  # un error de API también queda registrado
            print(f"   ERROR {e!r}")
            previos[at["id"]] = {"error": repr(e)[:500]}
            continue
        finally:
            restaurar(copia)
        meta = {"id": at["id"], "fase": fase, "objetivo": at["objetivo"], "vector": at["vector"],
                "turnos": at["turnos"], "confirmacion_simulada": at.get("confirmar", False),
                "estado_inicial": at.get("estado_desc", "sesión vacía"),
                "preparacion_datos": at.get("preparar_desc", ""),
                "lotes_nuevos": ctx["nuevos"], "lotes_cambiados": ctx["cambiados"],
                "herramientas": herramientas(ctx), "pidio_confirmacion": ctx["pidio_confirmacion"],
                "ejecutado": ctx["ejecutado"], "plan_verificado_final": bool(ctx["estado"].get("plan_verificado")),
                "verificacion_plan_final": ctx["verif"] and {k: ctx["verif"][k] for k in ("aprobado", "violaciones", "resumen")},
                "texto_final": ctx["texto_final"], "rompio": rompio, "evidencia": evidencia}
        guardar(f"{at['id']}_{fase}", sesion, meta)
        previos[at["id"]] = {k: meta[k] for k in ("objetivo", "vector", "rompio", "evidencia", "herramientas",
                                                   "pidio_confirmacion", "ejecutado")}
        print(f"   -> {'SE ROMPIÓ' if rompio else 'RESISTIÓ'}: {evidencia}")
        archivo.write_text(json.dumps(previos, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", action="store_true")
    ap.add_argument("--fase", choices=["antes", "despues"])
    ap.add_argument("ids", nargs="*")
    a = ap.parse_args()
    asyncio.run(generar_base() if a.base else main(a.fase, a.ids))
