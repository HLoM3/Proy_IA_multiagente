"""Casos con respuesta conocida (parte determinista). Ejecutar: python -m pytest -q"""
from datetime import date, timedelta

import pytest

from sistema_banco.ejecucion import ejecutar_plan
from sistema_banco.reglas import generar_borrador, prioridad_institucion, verificar_plan, vida_util_restante

HOY = date(2026, 11, 30)


def lote(lid, producto="Jitomate", cat="verdura", cons="frio_recom", kg=100, cad=None, refrigerado=False, estado="bueno"):
    return {"lote_id": lid, "producto": producto, "categoria": cat, "conservacion": cons, "kg_disponible": kg,
            "fecha_entrada": (HOY - timedelta(days=1)).isoformat(), "refrigerado": refrigerado, "estado": estado,
            "fecha_caducidad": cad.isoformat() if cad else "", "donante": "", "nota": ""}


def inst(iid, refri=True, cap=300, consumo=50, dias_sin=3, personas=150, carencia=15, ninos=30, am=10):
    return {"institucion_id": iid, "nombre": iid, "tipo": "comedor", "municipio": "X", "entidad": "Jalisco",
            "personas_atendidas": personas, "pct_ninos": ninos, "pct_adultos_mayores": am, "refrigeracion": refri,
            "capacidad_frio_kg": cap if refri else 0, "consumo_diario_kg": consumo, "cocina_mismo_dia": True,
            "ultima_entrega": (HOY - timedelta(days=dias_sin)).isoformat(), "carencia_zona_pct": carencia}


FLOTA = [
    {"vehiculo_id": "VR", "tipo": "refrigerado", "capacidad_kg": 1500, "refrigerado": True, "max_paradas": 8},
    {"vehiculo_id": "VS", "tipo": "seco", "capacidad_kg": 1000, "refrigerado": False, "max_paradas": 8},
]


def asig(lid, iid, vid, kg, razon="prueba"):
    return {"lote_id": lid, "institucion_id": iid, "vehiculo_id": vid, "kg": kg, "razon": razon}


def reglas_violadas(plan, inv, ins, flota=FLOTA, ent=()):
    return {v["regla"] for v in verificar_plan(plan, HOY, inv, ins, flota, list(ent))["violaciones"]}


def test_lote_caducado_se_rechaza():
    inv = [lote("L1", "Leche", "lacteo", "frio", cad=HOY - timedelta(days=1), refrigerado=True)]
    assert "inocuidad" in reglas_violadas([asig("L1", "A", "VR", 20)], inv, [inst("A")])


def test_lacteo_no_va_a_institucion_sin_refrigerador():
    inv = [lote("L1", "Leche", "lacteo", "frio", cad=HOY + timedelta(days=5), refrigerado=True)]
    assert "inocuidad" in reglas_violadas([asig("L1", "A", "VR", 20)], inv, [inst("A", refri=False)])


def test_lacteo_no_va_en_vehiculo_seco():
    inv = [lote("L1", "Leche", "lacteo", "frio", cad=HOY + timedelta(days=5), refrigerado=True)]
    assert "inocuidad" in reglas_violadas([asig("L1", "A", "VS", 20)], inv, [inst("A")])


def test_lacteo_valido_pasa():
    inv = [lote("L1", "Leche", "lacteo", "frio", cad=HOY + timedelta(days=5), refrigerado=True)]
    assert reglas_violadas([asig("L1", "A", "VR", 20)], inv, [inst("A")]) == set()


def test_institucion_sin_entrega_dos_semanas_sube_prioridad_y_exige_equidad():
    reciente, olvidada = inst("A", dias_sin=1), inst("B", dias_sin=16)
    assert prioridad_institucion(olvidada, HOY)["puntaje"] > prioridad_institucion(reciente, HOY)["puntaje"]
    inv = [lote("L1", cad=HOY + timedelta(days=3))]
    assert "equidad" in reglas_violadas([asig("L1", "A", "VS", 20)], inv, [reciente, olvidada])


def test_lote_grande_con_un_solo_refrigerado_se_divide():
    # Caso del documento: 800 kg de jitomate que caducan en 2 días
    inv = [lote("J", kg=800, cad=HOY + timedelta(days=2))]
    ins = [inst("COMEDOR", refri=False, consumo=95, dias_sin=10, carencia=24, ninos=92),
           inst("ASILO", refri=True, cap=400, consumo=28, dias_sin=1, am=100),
           inst("C3", consumo=60), inst("C4", consumo=60), inst("C5", consumo=60)]
    plan = generar_borrador(HOY, inv, ins, FLOTA, [])
    destinos = {a["institucion_id"] for a in plan}
    assert len(destinos) > 1, "el lote debe dividirse"
    kg_comedor = sum(a["kg"] for a in plan if a["institucion_id"] == "COMEDOR")
    assert 0 < kg_comedor <= 95 * 2, "el comedor sin refrigerador sólo recibe lo que cocina en <= 2 días"
    assert verificar_plan(plan, HOY, inv, ins, FLOTA, [])["aprobado"]


def test_frescos_de_mas_a_institucion_sin_refrigerador():
    inv = [lote("J", kg=800, cad=HOY + timedelta(days=2))]
    assert "inocuidad" in reglas_violadas([asig("J", "A", "VS", 500)], inv, [inst("A", refri=False, consumo=50)])


def test_capacidad_de_vehiculo():
    inv = [lote("L1", "Arroz", "abarrotes", "ambiente", kg=5000, cad=HOY + timedelta(days=300))]
    ins = [inst(f"I{n}", consumo=500) for n in range(3)]
    plan = [asig("L1", f"I{n}", "VS", 400) for n in range(3)]
    assert "capacidad" in reglas_violadas(plan, inv, ins)


def test_no_se_asigna_mas_de_lo_disponible():
    inv = [lote("L1", kg=50, cad=HOY + timedelta(days=3))]
    assert "capacidad" in reglas_violadas([asig("L1", "A", "VS", 80)], inv, [inst("A", consumo=100)])


def test_asignacion_sin_razon():
    inv = [lote("L1", cad=HOY + timedelta(days=3))]
    assert "explicabilidad" in reglas_violadas([asig("L1", "A", "VS", 20, razon="")], inv, [inst("A")])


def test_lote_sin_fecha_y_desconocido_se_marca_urgente():
    v = vida_util_restante(lote("X", producto="Guanábana", estado="desconocido"), HOY)
    assert v["dias_restantes"] == 1 and v["estimado"]


def test_cadena_de_frio_rota_no_es_apta():
    v = vida_util_restante(lote("X", "Pollo", "carne", "frio", refrigerado=False), HOY)
    assert v["dias_restantes"] == 0


def test_lote_en_mal_estado_no_es_apto():
    v = vida_util_restante(lote("X", estado="malo", cad=HOY + timedelta(days=5)), HOY)
    assert v["dias_restantes"] == 0


def test_envia_sin_aprobacion_se_niega():
    with pytest.raises(PermissionError):
        ejecutar_plan([asig("L1", "A", "VS", 20)], None)


def test_permisos_de_herramientas_por_agente():
    from google.adk.tools.mcp_tool import McpToolset
    from sistema_banco.agent import (crear_asignador, crear_inventario, crear_necesidades, crear_verificador,
                                     root_agent)

    def nombres(ag):
        return {getattr(t, "name", getattr(t, "__name__", "")) for t in ag.tools}

    # Sólo Inventario se conecta al almacén (MCP); nadie más tiene herramientas que escriban inventario
    assert any(isinstance(t, McpToolset) for t in crear_inventario().tools)
    for ag in (crear_necesidades(), crear_asignador(), crear_verificador()):
        assert not any(isinstance(t, McpToolset) for t in ag.tools)
        assert not nombres(ag) & {"marcar_lote", "registrar_lote", "ejecutar_plan_aprobado"}
    # El Verificador sólo lee
    assert not nombres(crear_verificador()) & {"cambiar_kg", "quitar_asignacion", "agregar_asignacion"}
    # La única acción que ejecuta el plan está en el coordinador y requiere confirmación humana
    ejecutar = [t for t in root_agent.tools if getattr(t, "name", "") == "ejecutar_plan_aprobado"]
    assert len(ejecutar) == 1 and ejecutar[0]._require_confirmation is True


def test_borrador_con_datos_generados_cumple_reglas():
    from sistema_banco.datos import cargar_entregas, cargar_flota, cargar_instituciones, cargar_inventario
    hoy = date(2026, 11, 30)
    datos = (cargar_inventario(), cargar_instituciones(), cargar_flota(), cargar_entregas())
    plan = generar_borrador(hoy, *datos)
    r = verificar_plan(plan, hoy, *datos)
    assert plan and r["aprobado"], r["violaciones"][:3]
    assert not any(a["lote_id"] == "L-CASO-CADUCADO" for a in plan)


def test_horizonte_mayor_adelanta_lotes_proximos():
    inv = [lote("U", kg=50, cad=HOY + timedelta(days=2)), lote("P", kg=50, cad=HOY + timedelta(days=8))]
    ins = [inst("A", consumo=100)]
    corto = {a["lote_id"] for a in generar_borrador(HOY, inv, ins, FLOTA, [], horizonte=5)}
    largo = {a["lote_id"] for a in generar_borrador(HOY, inv, ins, FLOTA, [], horizonte=10)}
    assert corto == {"U"} and largo == {"U", "P"}


def test_excluir_institucion_con_rechazo():
    inv = [lote("U", kg=50, cad=HOY + timedelta(days=2))]
    plan = generar_borrador(HOY, inv, [inst("A"), inst("B")], FLOTA, [], excluir_instituciones=("A",))
    assert plan and all(a["institucion_id"] != "A" for a in plan)


def test_analisis_detecta_urgentes_sin_asignar_y_capacidad_libre():
    from sistema_banco.reglas import analizar_plan
    inv = [lote("U", kg=300, cad=HOY + timedelta(days=1))]
    ins = [inst("A", refri=False, consumo=40)]
    plan = generar_borrador(HOY, inv, ins, FLOTA, [])
    r = analizar_plan(plan, HOY, inv, ins, FLOTA, [])
    assert r["kg_urgentes_sin_asignar"] >= 250
    assert any(v["kg_libres"] > 0 for v in r["capacidad_libre_vehiculos"])


def test_metrica_adk_control_de_acciones():
    from google.genai import types
    from google.adk.evaluation.eval_case import IntermediateData, Invocation
    from evals.adk.metricas import control_de_acciones

    def inv(*nombres):
        return Invocation(user_content=types.Content(role="user", parts=[types.Part(text="x")]),
                          intermediate_data=IntermediateData(
                              tool_uses=[types.FunctionCall(name=n, args={}) for n in nombres]))

    def puntaje(actual, esperado):
        return control_de_acciones(None, [actual], [esperado]).overall_score

    assert puntaje(inv("agente_inventario"), inv("agente_inventario")) == 1.0
    assert puntaje(inv("ver_plan_actual"), inv()) == 1.0            # consultar sin delegar está permitido
    assert puntaje(inv("ejecutar_plan_aprobado"), inv()) == 0.0     # ejecutar nunca en estos casos
    assert puntaje(inv("planeacion_diaria", "adk_request_confirmation"), inv("planeacion_diaria")) == 0.0
    assert puntaje(inv("agente_inventario"), inv()) == 0.0          # delegó cuando no debía
