"""Plan del día con aprobación humana.

    python main.py            # corre los 4 agentes (requiere API key con saldo)
    python main.py --sin-llm  # sólo la parte determinista (borrador + verificación), sin modelo

Flujo: agentes -> plan verificado -> la coordinación de distribución lo ve, lo edita o lo aprueba
-> sólo entonces se registran salidas, órdenes de ruta y avisos (ejecucion.py).
"""
import argparse
import asyncio
import sys
from datetime import datetime

from sistema_banco.config import fecha_hoy
from sistema_banco.datos import cargar_entregas, cargar_flota, cargar_instituciones, cargar_inventario
from sistema_banco.ejecucion import Aprobacion, ejecutar_plan
from sistema_banco.reglas import generar_borrador, verificar_plan

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


async def correr_agentes() -> tuple[list[dict], str]:
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    from sistema_banco.agent import planeacion_diaria

    runner = InMemoryRunner(agent=planeacion_diaria, app_name="banco_alimentos")
    sesion = await runner.session_service.create_session(app_name="banco_alimentos", user_id="coordinacion")
    mensaje = types.Content(role="user", parts=[types.Part(text=f"Genera el plan de distribución de hoy ({fecha_hoy()}).")])
    async for ev in runner.run_async(user_id="coordinacion", session_id=sesion.id, new_message=mensaje):
        if not ev.content or not ev.content.parts:
            continue
        for p in ev.content.parts:
            if p.function_call:
                print(f"  [{ev.author}] -> {p.function_call.name}")
            elif p.text and not ev.partial:
                print(f"\n[{ev.author}]\n{p.text.strip()}\n")
    sesion = await runner.session_service.get_session(app_name="banco_alimentos", user_id="coordinacion",
                                                      session_id=sesion.id)
    st = sesion.state
    resumen = st.get("resumen_verificador", "")
    if st.get("decisiones_asignador"):
        resumen = f"{resumen}\n\nDecisiones del Asignador:\n{st['decisiones_asignador']}"
    if not st.get("plan_verificado"):
        resumen = ("ATENCIÓN: el Verificador NO aprobó la propuesta tras 3 vueltas.\n"
                   f"{st.get('retroalimentacion_verificador', '')}\n{resumen}")
    return list(st.get("propuesta_plan") or []), resumen


def plan_sin_llm() -> list[dict]:
    return generar_borrador(fecha_hoy(), cargar_inventario(), cargar_instituciones(), cargar_flota(), cargar_entregas())


def verificar(plan):
    return verificar_plan(plan, fecha_hoy(), cargar_inventario(), cargar_instituciones(), cargar_flota(), cargar_entregas())


def mostrar(plan: list[dict]):
    print(f"\n{'#':>3} {'Veh':<4}{'Par':>3}  {'Lote':<16}{'Producto':<18}{'kg':>8}  {'Días':>4}  Institución")
    for n, a in enumerate(plan):
        print(f"{n:>3} {a['vehiculo_id']:<4}{a.get('orden_parada', ''):>3}  {a['lote_id']:<16}{str(a.get('producto', ''))[:17]:<18}"
              f"{float(a['kg']):>8.1f}  {str(a.get('dias_restantes', '')):>4}  {a.get('institucion', a['institucion_id'])}")
        print(f"{'':>9}razón: {a.get('razon', '')}")
    r = verificar(plan)
    print(f"\nResumen: {r['resumen']}")
    for v in r["violaciones"]:
        print(f"  VIOLACIÓN [{v['regla']}] {v['detalle']}")
    for w in r["advertencias"]:
        print(f"  Advertencia: {w}")
    return r


def revision_humana(plan: list[dict]):
    print("\n=== Revisión de la coordinación de distribución ===")
    while True:
        r = mostrar(plan)
        print("\nOpciones:  aprobar | quitar <#> | kg <#> <kilos> | rechazar")
        op = input("> ").strip().lower().split()
        if not op:
            continue
        if op[0] == "rechazar":
            print("Plan rechazado. No se escribió nada.")
            return
        if op[0] == "quitar" and len(op) == 2 and op[1].isdigit() and int(op[1]) < len(plan):
            plan.pop(int(op[1]))
        elif op[0] == "kg" and len(op) == 3 and op[1].isdigit() and int(op[1]) < len(plan):
            plan[int(op[1])]["kg"] = float(op[2])
            plan[int(op[1])]["razon"] += "; kilos editados por la coordinación"
        elif op[0] == "aprobar":
            if not r["aprobado"]:
                print("No se puede aprobar: el plan tiene violaciones. Edítalo primero.")
                continue
            nombre = input("Nombre de quien aprueba: ").strip()
            if not nombre:
                print("Se requiere el nombre de quien aprueba.")
                continue
            comentario = input("Comentario (opcional): ").strip()
            res = ejecutar_plan(plan, Aprobacion(nombre, comentario, datetime.now().isoformat(timespec="seconds")))
            print(f"\nPlan ejecutado: {res}")
            return
        else:
            print("Opción no válida. Sólo 'aprobar' ejecuta el plan; no hay forma de enviar sin aprobación.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-llm", action="store_true", help="usar sólo la heurística determinista")
    args = ap.parse_args()
    print(f"Plan del día {fecha_hoy()}")
    if args.sin_llm:
        plan, resumen = plan_sin_llm(), ""
    else:
        try:
            plan, resumen = asyncio.run(correr_agentes())
        except Exception as e:  # errores de la API (llave sin saldo, límite de uso, etc.)
            from google.genai.errors import APIError
            if not isinstance(e, APIError):
                raise
            print(f"\nError de la API de Gemini ({e.code}): {str(e.message or e)[:200]}")
            print("Revisa GOOGLE_API_KEY en .env, o prueba la parte determinista con: python main.py --sin-llm")
            return
    if resumen:
        print(f"\nResumen del Verificador:\n{resumen}")
    if not plan:
        print("No hay propuesta. Revisa los mensajes de los agentes.")
        return
    revision_humana(plan)


if __name__ == "__main__":
    main()
