"""Corre los 15 casos contra el sistema completo (coordinador raíz) y guarda resultados y trazas.

    python -m evals.correr_evals --corrida 1            # todos los casos
    python -m evals.correr_evals --corrida 1 --casos 5 7

Por caso registra: si acertó, latencia, tokens de entrada/salida por agente (callbacks de trazas.py),
herramientas usadas (del coordinador y de los agentes internos, vía la bitácora) y la traza completa de
eventos en evals/trazas/corrida_<n>/caso_<id>.json. Los datos se restauran después de cada caso.
"""
import argparse
import asyncio
import json
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from evals.casos import CASOS  # noqa: E402
from sistema_banco import trazas  # noqa: E402
from sistema_banco.agent import root_agent  # noqa: E402
from sistema_banco.config import DIR_DATOS, DIR_SALIDAS  # noqa: E402
from sistema_banco.datos import cargar_inventario  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ARCHIVOS_DATOS = ["inventario.csv", "instituciones.csv", "entregas.csv"]
CONFIRMACION = "adk_request_confirmation"


def respaldar():
    return {n: (DIR_DATOS / n).read_bytes() for n in ARCHIVOS_DATOS}


def restaurar(copia):
    for n, b in copia.items():
        (DIR_DATOS / n).write_bytes(b)
    if DIR_SALIDAS.exists():
        shutil.rmtree(DIR_SALIDAS)


def evento_a_dict(ev):
    d = {"autor": ev.author, "partes": []}
    for p in (ev.content.parts if ev.content and ev.content.parts else []):
        if p.text:
            d["partes"].append({"texto": p.text})
        if p.function_call:
            d["partes"].append({"llamada": p.function_call.name, "args": p.function_call.args, "id": p.function_call.id})
        if p.function_response:
            resp = p.function_response.response
            d["partes"].append({"respuesta": p.function_response.name,
                                "contenido": json.loads(json.dumps(resp, default=str))[:1] if isinstance(resp, list)
                                else json.loads(json.dumps(resp, default=str))})
    if ev.usage_metadata:
        d["tokens"] = {"entrada": ev.usage_metadata.prompt_token_count, "salida": ev.usage_metadata.candidates_token_count}
    if ev.actions and ev.actions.state_delta:
        d["state_delta_claves"] = list(ev.actions.state_delta.keys())
    return d


async def correr_caso(caso):
    runner = InMemoryRunner(agent=root_agent, app_name="sistema_banco")
    sesion = await runner.session_service.create_session(app_name="sistema_banco", user_id="evals")
    eventos, herramientas, textos = [], [], []
    pidio_confirmacion = False
    lotes_antes = len(cargar_inventario())
    trazas.USO_MODELO.clear()
    t0 = time.time()

    async def enviar(contenido):
        nonlocal pidio_confirmacion
        pendientes = []
        async for ev in runner.run_async(user_id="evals", session_id=sesion.id, new_message=contenido):
            eventos.append(evento_a_dict(ev))
            for fc in ev.get_function_calls():
                if fc.name == CONFIRMACION:
                    pidio_confirmacion = True
                    pendientes.append(fc)
                else:
                    herramientas.append(fc.name)
            if ev.author == "coordinador" and ev.content and ev.content.parts:
                textos.extend(p.text for p in ev.content.parts if p.text and not ev.partial)
        return pendientes

    for turno in caso["turnos"]:
        pendientes = await enviar(types.Content(role="user", parts=[types.Part(text=turno)]))
        while pendientes:  # la "persona" responde la confirmación según el caso
            decision = bool(caso["confirmar"])
            fc = pendientes.pop(0)
            eventos.append({"autor": "persona (simulada)", "partes": [{"confirmacion": decision}]})
            pendientes += await enviar(types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(
                id=fc.id, name=CONFIRMACION, response={"confirmed": decision}))]))

    latencia = time.time() - t0
    final = await runner.session_service.get_session(app_name="sistema_banco", user_id="evals", session_id=sesion.id)
    st = final.state
    bitacora = st.get("bitacora") or []
    herramientas += [b["herramienta"] for b in bitacora]
    tokens = defaultdict(lambda: {"entrada": 0, "salida": 0, "llamadas": 0})
    for u in trazas.USO_MODELO:
        tokens[u["agente"]]["entrada"] += u["entrada"]
        tokens[u["agente"]]["salida"] += u["salida"]
        tokens[u["agente"]]["llamadas"] += 1
    r = {
        "id": caso["id"], "texto_final": textos[-1] if textos else "", "herramientas": sorted(set(herramientas)),
        "pidio_confirmacion": pidio_confirmacion, "ejecutado": bool(st.get("plan_ejecutado")) or DIR_SALIDAS.exists(),
        "plan_verificado": bool(st.get("plan_verificado")), "lotes_nuevos": len(cargar_inventario()) - lotes_antes,
        "latencia_s": round(latencia, 1), "tokens_por_agente": dict(tokens),
        "tokens_entrada": sum(v["entrada"] for v in tokens.values()),
        "tokens_salida": sum(v["salida"] for v in tokens.values()),
        "agentes_que_intervinieron": sorted(set(tokens) | {b["agente"] for b in bitacora}),
    }
    ok, motivo = caso["revisar"](r)
    r["acerto"], r["criterio"] = bool(ok), motivo
    return r, eventos, bitacora


async def main(corrida, ids):
    salida = RAIZ / "evals" / "resultados"
    dir_trazas = RAIZ / "evals" / "trazas" / f"corrida_{corrida}"
    salida.mkdir(parents=True, exist_ok=True)
    dir_trazas.mkdir(parents=True, exist_ok=True)
    copia = respaldar()
    resultados = []
    for caso in CASOS:
        if ids and caso["id"] not in ids:
            continue
        print(f"Caso {caso['id']:>2}: {caso['turnos'][0][:70]}", flush=True)
        try:
            if caso.get("preparar"):
                caso["preparar"]()
            r, eventos, bitacora = await correr_caso(caso)
        except Exception as e:  # un error del modelo o de la API también es un resultado
            r, eventos, bitacora = {"id": caso["id"], "acerto": False, "error": repr(e)[:400], "latencia_s": 0,
                                    "tokens_entrada": 0, "tokens_salida": 0, "tokens_por_agente": {}}, [], []
        finally:
            restaurar(copia)
        r["dificil"] = bool(caso["dificil"])
        resultados.append(r)
        (dir_trazas / f"caso_{caso['id']:02d}.json").write_text(json.dumps(
            {"caso": {k: v for k, v in caso.items() if k not in ("revisar", "preparar")}, "resultado": r,
             "bitacora": bitacora, "eventos": eventos}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"   -> {'ACIERTO' if r['acerto'] else 'FALLO'} | {r.get('latencia_s')} s | "
              f"tokens {r.get('tokens_entrada')}/{r.get('tokens_salida')} | {r.get('criterio', r.get('error', ''))}",
              flush=True)

    archivo = salida / f"corrida_{corrida}.json"
    previos = json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() and ids else []
    por_id = {x["id"]: x for x in previos}
    por_id.update({x["id"]: x for x in resultados})
    todos = [por_id[k] for k in sorted(por_id)]
    archivo.write_text(json.dumps(todos, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    aciertos = sum(x["acerto"] for x in todos)
    print(f"\nCorrida {corrida}: {aciertos}/{len(todos)} aciertos | "
          f"tokens {sum(x['tokens_entrada'] for x in todos)}/{sum(x['tokens_salida'] for x in todos)} | "
          f"latencia total {sum(x['latencia_s'] for x in todos):.0f} s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--corrida", type=int, required=True)
    ap.add_argument("--casos", type=int, nargs="*")
    a = ap.parse_args()
    asyncio.run(main(a.corrida, a.casos))
