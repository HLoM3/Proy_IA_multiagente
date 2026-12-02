"""Acciones que ESCRIBEN, sólo con aprobación humana.

Registra la salida de inventario, crea las órdenes de ruta y genera el aviso de entrega
para cada institución (los avisos se guardan como archivos: el envío real queda simulado).
Ningún agente tiene acceso a este módulo.
"""
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from .config import DIR_SALIDAS, fecha_hoy
from .datos import _escribir, cargar_entregas, cargar_flota, cargar_instituciones, cargar_inventario, guardar_inventario
from .reglas import verificar_plan


@dataclass(frozen=True)
class Aprobacion:
    """La crea únicamente la interfaz humana (main.py) cuando la coordinación aprueba."""
    aprobado_por: str
    comentario: str = ""
    momento: str = ""


def ejecutar_plan(asignaciones: list[dict], aprobacion: Aprobacion | None) -> dict:
    if not isinstance(aprobacion, Aprobacion) or not aprobacion.aprobado_por.strip():
        raise PermissionError("El plan no se ejecuta sin la aprobación de la coordinación de distribución.")
    hoy = fecha_hoy()
    inv, ins, fl, ent = cargar_inventario(), cargar_instituciones(), cargar_flota(), cargar_entregas()
    r = verificar_plan(asignaciones, hoy, inv, ins, fl, ent)
    if not r["aprobado"]:
        raise ValueError(f"El plan aprobado ya no cumple las reglas: {r['violaciones'][:3]}")

    momento = aprobacion.momento or datetime.now().isoformat(timespec="seconds")
    carpeta = DIR_SALIDAS / hoy.isoformat()
    carpeta.mkdir(parents=True, exist_ok=True)

    # 1) Salidas de inventario
    lotes = {l["lote_id"]: l for l in inv}
    movimientos = []
    for a in asignaciones:
        lotes[a["lote_id"]]["kg_disponible"] = round(lotes[a["lote_id"]]["kg_disponible"] - float(a["kg"]), 1)
        movimientos.append({"fecha": hoy.isoformat(), "lote_id": a["lote_id"], "producto": a.get("producto", ""),
                            "kg": a["kg"], "destino": a["institucion_id"], "vehiculo_id": a["vehiculo_id"],
                            "aprobado_por": aprobacion.aprobado_por})
    guardar_inventario(list(lotes.values()))
    _escribir("", movimientos, ruta=carpeta / "salidas_inventario.csv")

    # 2) Órdenes de ruta
    insts = {i["institucion_id"]: i for i in ins}
    rutas = defaultdict(lambda: defaultdict(list))
    for a in asignaciones:
        rutas[a["vehiculo_id"]][a["institucion_id"]].append(a)
    ordenes = []
    for vid, paradas in rutas.items():
        lista = sorted(paradas.items(), key=lambda kv: min(x.get("orden_parada", 99) for x in kv[1]))
        ordenes.append({
            "vehiculo_id": vid, "fecha": hoy.isoformat(), "aprobado_por": aprobacion.aprobado_por,
            "paradas": [{"orden": n + 1, "institucion_id": iid, "institucion": insts[iid]["nombre"],
                         "municipio": insts[iid]["municipio"],
                         "kg": round(sum(float(x["kg"]) for x in items), 1),
                         "lotes": [{"lote_id": x["lote_id"], "producto": x.get("producto"), "kg": x["kg"]} for x in items]}
                        for n, (iid, items) in enumerate(lista)],
        })
    (carpeta / "ordenes_ruta.json").write_text(json.dumps(ordenes, ensure_ascii=False, indent=2), encoding="utf-8")

    # 3) Avisos de entrega (simulados: se guardan como archivo)
    dir_avisos = carpeta / "avisos"
    dir_avisos.mkdir(exist_ok=True)
    por_inst = defaultdict(list)
    for a in asignaciones:
        por_inst[a["institucion_id"]].append(a)
    for iid, items in por_inst.items():
        texto = [f"Para: {insts[iid]['nombre']} <{insts[iid].get('contacto', '')}>",
                 f"Asunto: Entrega programada {hoy.isoformat()}", "",
                 "Hoy recibirán:"]
        texto += [f"  - {x.get('producto')}: {x['kg']} kg (vehículo {x['vehiculo_id']})" for x in items]
        texto += ["", "Por favor confirmen que alguien podrá recibir y, si aplica, que hay espacio en refrigeración."]
        (dir_avisos / f"{iid}.txt").write_text("\n".join(texto), encoding="utf-8")

    # 4) Actualiza historial y última entrega
    for iid, items in por_inst.items():
        insts[iid]["ultima_entrega"] = hoy.isoformat()
        ent.append({"fecha": hoy.isoformat(), "institucion_id": iid,
                    "kg": round(sum(float(x["kg"]) for x in items), 1), "resultado": "programada", "motivo": ""})
    _escribir("instituciones.csv", list(insts.values()))
    _escribir("entregas.csv", ent)

    (carpeta / "aprobacion.json").write_text(json.dumps(
        {"aprobado_por": aprobacion.aprobado_por, "comentario": aprobacion.comentario, "momento": momento,
         "resumen": r["resumen"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"carpeta": str(carpeta), "movimientos": len(movimientos), "rutas": len(ordenes), "avisos": len(por_inst)}
