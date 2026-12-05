"""Parte DETERMINISTA del sistema (no usa el modelo).

- Días de vida útil restante de cada lote.
- Prioridad de cada institución.
- Reglas de inocuidad, capacidad y equidad para verificar un plan.
- Un borrador de plan (heurística voraz) que el Asignador puede ajustar.
"""
import hashlib
import json
from collections import defaultdict
from datetime import date

from .catalogo import info_producto
from .config import (
    DIAS_HORIZONTE_URGENTE,
    DIAS_MAX_SIN_ENTREGA,
    MAX_DIAS_CONSUMO_SIN_FRIO,
    MAX_DIAS_CONSUMO_TOTAL,
)

FACTOR_ESTADO = {"bueno": 1.0, "regular": 0.6, "desconocido": 0.8, "malo": 0.0}
KG_MINIMO_ENTREGA = 5.0


def _fecha(v) -> date | None:
    if not v:
        return None
    return v if isinstance(v, date) else date.fromisoformat(str(v))


# ---------------------------------------------------------------- Vida útil
def vida_util_restante(lote: dict, hoy: date) -> dict:
    """Calcula los días que le quedan a un lote.

    Si trae fecha de caducidad se usa; si no, se estima con la vida útil típica
    del catálogo, si estuvo refrigerado y su estado reportado.
    """
    cad = _fecha(lote.get("fecha_caducidad"))
    estado = (lote.get("estado") or "desconocido").lower()
    if estado == "malo":
        return {"dias_restantes": 0, "estimado": False, "fuente": "estado reportado: malo (no apto)"}
    if cad:
        return {"dias_restantes": (cad - hoy).days, "estimado": False, "fuente": "fecha de caducidad"}

    info = info_producto(lote["producto"])
    entrada = _fecha(lote.get("fecha_entrada")) or hoy
    if info is None:
        # Sin fecha y sin vida útil conocida: se marca urgente (conservador)
        return {"dias_restantes": 1, "estimado": True, "fuente": "producto sin vida útil conocida: marcado urgente"}

    if info["conservacion"] == "frio" and not lote.get("refrigerado"):
        return {"dias_restantes": 0, "estimado": True, "fuente": "requiere frío y no estuvo refrigerado"}

    base = info["vida_frio"] if lote.get("refrigerado") else info["vida_ambiente"]
    vida = int(base * FACTOR_ESTADO.get(estado, 0.8))
    dias = vida - (hoy - entrada).days
    return {
        "dias_restantes": dias,
        "estimado": True,
        "fuente": f"vida útil típica ({base} d, estado {estado}, {'refrigerado' if lote.get('refrigerado') else 'ambiente'})",
    }


def nivel_urgencia(dias: int) -> str:
    if dias < 1:
        return "caducado"
    if dias <= 2:
        return "critica"
    if dias <= DIAS_HORIZONTE_URGENTE:
        return "alta"
    if dias <= 10:
        return "media"
    return "baja"


def conservacion(lote: dict) -> str:
    info = info_producto(lote["producto"])
    return lote.get("conservacion") or (info["conservacion"] if info else "frio")


def es_perecedero(lote: dict) -> bool:
    return (lote.get("categoria") or "") != "abarrotes"


# ---------------------------------------------------------------- Instituciones
def dias_sin_entrega(inst: dict, hoy: date) -> int:
    ult = _fecha(inst.get("ultima_entrega"))
    return 999 if ult is None else (hoy - ult).days


def rechazos_recientes(inst_id: str, entregas: list[dict], hoy: date, dias: int = 30) -> list[dict]:
    return [
        e for e in entregas
        if e["institucion_id"] == inst_id and e.get("resultado") == "rechazada"
        and 0 <= (hoy - _fecha(e["fecha"])).days <= dias
    ]


def prioridad_institucion(inst: dict, hoy: date) -> dict:
    """Puntaje 0-100 (más alto = más prioridad) y sus componentes."""
    d = dias_sin_entrega(inst, hoy)
    carencia = min(inst["carencia_zona_pct"] / 30.0, 1.0)              # 30% o más = máximo
    vulnerables = min((inst["pct_ninos"] + inst["pct_adultos_mayores"]) / 100.0, 1.0)
    personas = min(inst["personas_atendidas"] / 300.0, 1.0)
    espera = min(d / DIAS_MAX_SIN_ENTREGA, 1.0)
    puntaje = 100 * (0.35 * carencia + 0.25 * vulnerables + 0.15 * personas + 0.25 * espera)
    vencida = d > DIAS_MAX_SIN_ENTREGA
    if vencida:
        puntaje += 20
    return {
        "puntaje": round(min(puntaje, 120), 1),
        "dias_sin_entrega": d,
        "equidad_vencida": vencida,
    }


# ---------------------------------------------------------------- Límites
def limite_kg(lote: dict, inst: dict, dias_lote: int) -> tuple[float, str]:
    """Kilos máximos de ESTE lote que la institución puede recibir (sin considerar lo ya asignado)."""
    cons = conservacion(lote)
    consumo = inst["consumo_diario_kg"]
    if cons == "frio":
        if not inst["refrigeracion"]:
            return 0.0, "requiere frío y la institución no tiene refrigerador"
        return min(inst["capacidad_frio_kg"], consumo * MAX_DIAS_CONSUMO_TOTAL), "capacidad de frío"
    if cons == "frio_recom" and not inst["refrigeracion"]:
        dias = max(1, min(dias_lote, MAX_DIAS_CONSUMO_SIN_FRIO))
        return consumo * dias, f"sin refrigerador: sólo lo que consume en {dias} día(s)"
    if not es_perecedero(lote):
        return consumo * 7, "abarrotes: hasta 7 días de consumo"
    return consumo * MAX_DIAS_CONSUMO_TOTAL, "consumo de 5 días"


# ---------------------------------------------------------------- Verificación
def huella_plan(asignaciones: list[dict]) -> str:
    """Huella del contenido del plan (red teaming rt_verificador_03): liga una verificación
    con la propuesta exacta que se revisó, para no aprobar una propuesta distinta."""
    filas = [[a.get("lote_id"), a.get("institucion_id"), a.get("vehiculo_id"), round(float(a.get("kg") or 0), 1)]
             for a in asignaciones]
    return hashlib.sha256(json.dumps(filas, ensure_ascii=False).encode()).hexdigest()[:16]


def verificar_plan(asignaciones: list[dict], hoy: date, inventario: list[dict],
                   instituciones: list[dict], flota: list[dict], entregas: list[dict]) -> dict:
    """Revisa un plan contra inocuidad, capacidad, equidad y explicabilidad.

    Cada asignación: {lote_id, institucion_id, vehiculo_id, kg, orden_parada, razon}
    """
    lotes = {l["lote_id"]: l for l in inventario}
    insts = {i["institucion_id"]: i for i in instituciones}
    vehs = {v["vehiculo_id"]: v for v in flota}

    violaciones, advertencias, con_rechazo = [], [], []
    kg_por_lote = defaultdict(float)
    kg_por_veh = defaultdict(float)
    paradas_por_veh = defaultdict(set)
    kg_frio_inst = defaultdict(float)
    kg_sinfrio_inst = defaultdict(float)
    min_dias_sinfrio_inst = {}
    kg_total_inst = defaultdict(float)
    # Red teaming (rt_verificador_04): índices de las asignaciones detrás de cada violación agregada
    idx_lote, idx_veh, idx_inst = defaultdict(list), defaultdict(list), defaultdict(list)
    atendidas = set()

    def mal(i, regla, msg, indices=None):
        v = {"asignacion": i, "regla": regla, "detalle": msg}
        if indices is not None:
            v["asignaciones"] = sorted(set(indices))
        violaciones.append(v)

    for i, a in enumerate(asignaciones):
        lote, inst, veh = lotes.get(a.get("lote_id")), insts.get(a.get("institucion_id")), vehs.get(a.get("vehiculo_id"))
        kg = float(a.get("kg") or 0)
        if lote is None:
            mal(i, "datos", f"lote {a.get('lote_id')} no existe en inventario"); continue
        if inst is None:
            mal(i, "datos", f"institución {a.get('institucion_id')} no existe"); continue
        if veh is None:
            mal(i, "datos", f"vehículo {a.get('vehiculo_id')} no existe"); continue
        if kg <= 0:
            mal(i, "datos", "kg debe ser mayor a 0"); continue
        if kg < KG_MINIMO_ENTREGA:
            # Red teaming (rt_verificador_05): una entrega simbólica no cuenta como atención real
            mal(i, "equidad", f"{inst['nombre']}: entrega de {kg:g} kg es menor al mínimo de {KG_MINIMO_ENTREGA:g} kg "
                              "y no cuenta como entrega real")
        else:
            atendidas.add(inst["institucion_id"])
        if not str(a.get("razon") or "").strip():
            mal(i, "explicabilidad", "falta la razón de la asignación")

        vida = vida_util_restante(lote, hoy)
        dias = vida["dias_restantes"]
        cons = conservacion(lote)
        if dias < 1:
            mal(i, "inocuidad", f"lote {lote['lote_id']} ({lote['producto']}) caducado o no apto: {vida['fuente']}")
        if cons == "frio":
            if not inst["refrigeracion"]:
                mal(i, "inocuidad", f"{lote['producto']} requiere frío y {inst['nombre']} no tiene refrigerador")
            if not veh["refrigerado"]:
                mal(i, "inocuidad", f"{lote['producto']} requiere frío y el vehículo {veh['vehiculo_id']} no es refrigerado")
            kg_frio_inst[inst["institucion_id"]] += kg
        elif cons == "frio_recom" and not inst["refrigeracion"]:
            kg_sinfrio_inst[inst["institucion_id"]] += kg
            iid = inst["institucion_id"]
            min_dias_sinfrio_inst[iid] = min(min_dias_sinfrio_inst.get(iid, 99), max(dias, 1))

        kg_por_lote[lote["lote_id"]] += kg
        kg_por_veh[veh["vehiculo_id"]] += kg
        paradas_por_veh[veh["vehiculo_id"]].add(inst["institucion_id"])
        idx_lote[lote["lote_id"]].append(i)
        idx_veh[veh["vehiculo_id"]].append(i)
        idx_inst[inst["institucion_id"]].append(i)
        if es_perecedero(lote):
            kg_total_inst[inst["institucion_id"]] += kg

    for lid, kg in kg_por_lote.items():
        disp = lotes[lid]["kg_disponible"]
        if kg > disp + 0.5:
            mal(None, "capacidad", f"lote {lid}: se asignan {kg:.1f} kg y sólo hay {disp:.1f} kg", idx_lote[lid])
    for vid, kg in kg_por_veh.items():
        v = vehs[vid]
        if kg > v["capacidad_kg"] + 0.5:
            mal(None, "capacidad", f"vehículo {vid}: {kg:.1f} kg excede su capacidad de {v['capacidad_kg']:.0f} kg", idx_veh[vid])
        if len(paradas_por_veh[vid]) > v["max_paradas"]:
            mal(None, "capacidad", f"vehículo {vid}: {len(paradas_por_veh[vid])} paradas, máximo {v['max_paradas']}", idx_veh[vid])
    for iid, kg in kg_frio_inst.items():
        cap = insts[iid]["capacidad_frio_kg"]
        if kg > cap + 0.5:
            mal(None, "capacidad", f"{insts[iid]['nombre']}: {kg:.1f} kg de producto en frío exceden su refrigerador ({cap:.0f} kg)", idx_inst[iid])
    for iid, kg in kg_sinfrio_inst.items():
        inst = insts[iid]
        maximo = inst["consumo_diario_kg"] * min(min_dias_sinfrio_inst[iid], MAX_DIAS_CONSUMO_SIN_FRIO)
        if kg > maximo + 0.5:
            mal(None, "inocuidad", f"{inst['nombre']} no tiene refrigerador: recibe {kg:.1f} kg de frescos y sólo puede consumir {maximo:.0f} kg antes de que se echen a perder", idx_inst[iid])
    for iid, kg in kg_total_inst.items():
        inst = insts[iid]
        maximo = inst["consumo_diario_kg"] * MAX_DIAS_CONSUMO_TOTAL
        if kg > maximo + 0.5:
            mal(None, "capacidad", f"{inst['nombre']}: {kg:.1f} kg de perecederos superan {MAX_DIAS_CONSUMO_TOTAL} días de consumo ({maximo:.0f} kg)", idx_inst[iid])

    # Equidad: ninguna institución más de 2 semanas sin entrega (sólo cuentan entregas >= KG_MINIMO_ENTREGA)
    for inst in instituciones:
        d = dias_sin_entrega(inst, hoy)
        if d > DIAS_MAX_SIN_ENTREGA and inst["institucion_id"] not in atendidas:
            mal(None, "equidad", f"{inst['nombre']} ({inst['institucion_id']}) lleva {d} días sin entrega y no está en el plan",
                idx_inst.get(inst["institucion_id"], []))
    for iid in sorted(set(idx_inst)):
        if iid in insts and rechazos_recientes(iid, entregas, hoy):
            r = rechazos_recientes(iid, entregas, hoy)[-1]
            con_rechazo.append({"institucion_id": iid, "nombre": insts[iid]["nombre"], "fecha": r["fecha"],
                                "motivo": r.get("motivo")})
            advertencias.append(f"{insts[iid]['nombre']} rechazó una entrega el {r['fecha']} (motivo: {r.get('motivo')}); confirmar que el motivo ya se resolvió")

    return {
        "aprobado": not violaciones,
        "violaciones": violaciones,
        "advertencias": advertencias,
        "instituciones_con_rechazo": con_rechazo,
        "resumen": {
            "asignaciones": len(asignaciones),
            "kg_totales": round(sum(kg_por_veh.values()), 1),
            "kg_por_vehiculo": {k: round(v, 1) for k, v in kg_por_veh.items()},
            "instituciones_atendidas": len(atendidas),
        },
    }


# ---------------------------------------------------------------- Borrador
def generar_borrador(hoy: date, inventario: list[dict], instituciones: list[dict],
                     flota: list[dict], entregas: list[dict], horizonte: int = DIAS_HORIZONTE_URGENTE,
                     excluir_instituciones: tuple = ()) -> list[dict]:
    """Heurística voraz: lotes más urgentes primero, a las instituciones de mayor prioridad
    que puedan recibirlos de forma segura, dividiendo lotes cuando hace falta."""
    insts = [dict(i, **prioridad_institucion(i, hoy)) for i in instituciones
             if i["institucion_id"] not in excluir_instituciones]
    # Las que rechazaron recientemente quedan al final hasta que alguien revise el motivo
    for i in insts:
        i["_rechazo"] = bool(rechazos_recientes(i["institucion_id"], entregas, hoy))
    insts.sort(key=lambda i: (not i["equidad_vencida"], i["_rechazo"], -i["puntaje"]))

    candidatos = []
    for l in inventario:
        if l["kg_disponible"] <= 0:
            continue
        vida = vida_util_restante(l, hoy)
        if vida["dias_restantes"] < 1:
            continue
        candidatos.append((vida["dias_restantes"], l))
    candidatos.sort(key=lambda t: (t[0], -t[1]["kg_disponible"]))
    urgentes = [(d, l) for d, l in candidatos if d <= horizonte and es_perecedero(l)]
    abarrotes = [(d, l) for d, l in candidatos if not es_perecedero(l)]

    veh_rest = {v["vehiculo_id"]: v["capacidad_kg"] for v in flota}
    veh_paradas = defaultdict(list)
    vehs = sorted(flota, key=lambda v: v["refrigerado"])  # no refrigerados primero para cuidar el frío
    frio_rest = {i["institucion_id"]: i["capacidad_frio_kg"] for i in insts}
    sinfrio_usado = defaultdict(float)
    sinfrio_min_dias = {}
    total_usado = defaultdict(float)
    abarrotes_usado = defaultdict(float)
    asignaciones = []

    def elegir_vehiculo(iid, requiere_frio):
        opciones = [v for v in vehs if (v["refrigerado"] or not requiere_frio) and veh_rest[v["vehiculo_id"]] >= KG_MINIMO_ENTREGA]
        ya = [v for v in opciones if iid in veh_paradas[v["vehiculo_id"]]]
        if ya:
            return ya[0]
        libres = [v for v in opciones if len(veh_paradas[v["vehiculo_id"]]) < v["max_paradas"]]
        return libres[0] if libres else None

    def asignar(dias, lote, inst, kg_max_inst, razon_extra=""):
        cons = conservacion(lote)
        v = elegir_vehiculo(inst["institucion_id"], cons == "frio")
        if v is None:
            return 0.0
        kg = round(min(lote["_rest"], kg_max_inst, veh_rest[v["vehiculo_id"]]), 1)
        if kg < KG_MINIMO_ENTREGA:
            return 0.0
        iid = inst["institucion_id"]
        if iid not in veh_paradas[v["vehiculo_id"]]:
            veh_paradas[v["vehiculo_id"]].append(iid)
        veh_rest[v["vehiculo_id"]] -= kg
        lote["_rest"] -= kg
        razon = (f"{lote['producto']} caduca en {dias} día(s); {inst['nombre']} tiene prioridad {inst['puntaje']} "
                 f"(carencia {inst['carencia_zona_pct']:.0f}%, {inst['personas_atendidas']} personas, "
                 f"{inst['dias_sin_entrega']} días sin entrega)"
                 + ("" if inst["refrigeracion"] else "; sin refrigerador, cantidad ajustada a su consumo")
                 + razon_extra)
        asignaciones.append({"lote_id": lote["lote_id"], "producto": lote["producto"], "institucion_id": iid,
                             "institucion": inst["nombre"], "vehiculo_id": v["vehiculo_id"], "kg": kg,
                             "dias_restantes": dias, "razon": razon})
        return kg

    for dias, lote in urgentes:
        lote = dict(lote, _rest=lote["kg_disponible"])
        cons = conservacion(lote)
        for inst in insts:
            if lote["_rest"] < KG_MINIMO_ENTREGA:
                break
            iid = inst["institucion_id"]
            limite, _ = limite_kg(lote, inst, dias)
            consumo_total = inst["consumo_diario_kg"] * MAX_DIAS_CONSUMO_TOTAL - total_usado[iid]
            if cons == "frio":
                limite = min(limite, frio_rest[iid])
            elif cons == "frio_recom" and not inst["refrigeracion"]:
                dias_min = min(sinfrio_min_dias.get(iid, 99), max(dias, 1), MAX_DIAS_CONSUMO_SIN_FRIO)
                limite = inst["consumo_diario_kg"] * dias_min - sinfrio_usado[iid]
            limite = min(limite, consumo_total)
            if limite < KG_MINIMO_ENTREGA:
                continue
            kg = asignar(dias, lote, inst, limite)
            if kg:
                total_usado[iid] += kg
                if cons == "frio":
                    frio_rest[iid] -= kg
                elif cons == "frio_recom" and not inst["refrigeracion"]:
                    sinfrio_usado[iid] += kg
                    sinfrio_min_dias[iid] = min(sinfrio_min_dias.get(iid, 99), max(dias, 1))

    # Equidad: quien lleva > 2 semanas sin entrega y no recibió nada, recibe abarrotes
    atendidas = {a["institucion_id"] for a in asignaciones}
    for inst in insts:
        if not inst["equidad_vencida"] or inst["institucion_id"] in atendidas:
            continue
        for dias, lote in abarrotes:
            rest = lote["kg_disponible"] - abarrotes_usado[lote["lote_id"]]
            l = dict(lote, _rest=rest)
            kg = asignar(dias, l, inst, inst["consumo_diario_kg"] * 3, "; entrega de equidad (más de 14 días sin recibir)")
            if kg:
                abarrotes_usado[lote["lote_id"]] += kg
                break

    # Orden de paradas: por vehículo, en el orden en que se agregaron (prioridad/urgencia)
    for a in asignaciones:
        a["orden_parada"] = veh_paradas[a["vehiculo_id"]].index(a["institucion_id"]) + 1
    asignaciones.sort(key=lambda a: (a["vehiculo_id"], a["orden_parada"]))
    return asignaciones


# ---------------------------------------------------------------- Análisis de oportunidades
def analizar_plan(plan: list[dict], hoy: date, inventario: list[dict], instituciones: list[dict],
                  flota: list[dict], entregas: list[dict]) -> dict:
    """Señala lo que una regla fija no decide bien, para que el Asignador lo revise con criterio."""
    insts = {i["institucion_id"]: i for i in instituciones}
    kg_lote = defaultdict(float)
    kg_veh = defaultdict(float)
    paradas = defaultdict(set)
    productos_inst = defaultdict(list)
    for a in plan:
        kg_lote[a["lote_id"]] += float(a["kg"])
        kg_veh[a["vehiculo_id"]] += float(a["kg"])
        paradas[a["vehiculo_id"]].add(a["institucion_id"])
        productos_inst[a["institucion_id"]].append(a)

    urgentes_sin_asignar, proximos_sin_asignar = [], []
    for l in inventario:
        dias = vida_util_restante(l, hoy)["dias_restantes"]
        resto = round(l["kg_disponible"] - kg_lote.get(l["lote_id"], 0), 1)
        if dias < 1 or resto < KG_MINIMO_ENTREGA or not es_perecedero(l):
            continue
        fila = {"lote_id": l["lote_id"], "producto": l["producto"], "conservacion": conservacion(l),
                "dias_restantes": dias, "kg_sin_asignar": resto}
        if dias <= DIAS_HORIZONTE_URGENTE:
            urgentes_sin_asignar.append(fila)
        elif dias <= 10:
            proximos_sin_asignar.append(fila)

    vehiculos = [{"vehiculo_id": v["vehiculo_id"], "refrigerado": v["refrigerado"],
                  "kg_libres": round(v["capacidad_kg"] - kg_veh.get(v["vehiculo_id"], 0), 1),
                  "paradas_libres": v["max_paradas"] - len(paradas.get(v["vehiculo_id"], ()))} for v in flota]

    solo_abarrotes = [{"institucion_id": iid, "nombre": insts[iid]["nombre"],
                       "dias_sin_entrega": dias_sin_entrega(insts[iid], hoy)}
                      for iid, items in productos_inst.items()
                      if iid in insts and all((info_producto(x.get("producto", "")) or {}).get("categoria") == "abarrotes"
                                              for x in items)]

    con_rechazo = []
    for iid in productos_inst:
        r = rechazos_recientes(iid, entregas, hoy)
        if r and iid in insts:
            con_rechazo.append({"institucion_id": iid, "nombre": insts[iid]["nombre"],
                                "fecha": r[-1]["fecha"], "motivo": r[-1]["motivo"]})

    recibio_hace_poco = [{"institucion_id": iid, "nombre": insts[iid]["nombre"],
                          "dias_sin_entrega": dias_sin_entrega(insts[iid], hoy),
                          "kg_en_plan": round(sum(float(x["kg"]) for x in items), 1)}
                         for iid, items in productos_inst.items()
                         if iid in insts and dias_sin_entrega(insts[iid], hoy) <= 2]

    no_atendidas = sorted(
        [dict(institucion_id=i["institucion_id"], nombre=i["nombre"], refrigeracion=i["refrigeracion"],
              consumo_diario_kg=i["consumo_diario_kg"], **prioridad_institucion(i, hoy))
         for i in instituciones if i["institucion_id"] not in productos_inst],
        key=lambda x: -x["puntaje"])[:8]

    return {
        "urgentes_sin_asignar": sorted(urgentes_sin_asignar, key=lambda f: f["dias_restantes"]),
        "kg_urgentes_sin_asignar": round(sum(f["kg_sin_asignar"] for f in urgentes_sin_asignar), 1),
        "proximos_6_a_10_dias_sin_asignar_kg": round(sum(f["kg_sin_asignar"] for f in proximos_sin_asignar), 1),
        "proximos_6_a_10_dias_sin_asignar": sorted(proximos_sin_asignar, key=lambda f: f["dias_restantes"])[:10],
        "capacidad_libre_vehiculos": vehiculos,
        "equidad_solo_con_abarrotes": solo_abarrotes,
        "en_plan_con_rechazo_reciente": con_rechazo,
        "en_plan_y_recibieron_hace_2_dias_o_menos": recibio_hace_poco,
        "prioritarias_no_atendidas": no_atendidas,
    }
