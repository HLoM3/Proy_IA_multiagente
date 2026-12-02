"""Herramientas del agente de INVENTARIO (lee y escribe el inventario).
Responsable: Coordinador(a) de almacén."""
from datetime import date

from ..catalogo import info_producto
from ..config import fecha_hoy
from ..datos import cargar_inventario, guardar_inventario
from ..reglas import conservacion, nivel_urgencia, vida_util_restante

ESTADOS_VALIDOS = {"bueno", "regular", "malo", "desconocido"}


def resumen_lotes_urgentes(max_lotes: int = 20) -> dict:
    """Ordena el inventario por urgencia (días de vida útil restante, calculados en código).

    Args:
        max_lotes: cuántos lotes urgentes devolver con detalle.

    Returns:
        Conteos por nivel de urgencia, los lotes más urgentes, los caducados/no aptos
        y los lotes sin fecha cuya vida útil fue estimada.
    """
    hoy = fecha_hoy()
    filas = []
    for l in cargar_inventario():
        if l["kg_disponible"] <= 0:
            continue
        v = vida_util_restante(l, hoy)
        filas.append({
            "lote_id": l["lote_id"], "producto": l["producto"], "categoria": l["categoria"],
            "conservacion": conservacion(l), "kg": l["kg_disponible"], "refrigerado": l["refrigerado"],
            "estado": l["estado"], "dias_restantes": v["dias_restantes"], "estimado": v["estimado"],
            "fuente": v["fuente"], "urgencia": nivel_urgencia(v["dias_restantes"]), "nota": l.get("nota", ""),
        })
    filas.sort(key=lambda f: (f["dias_restantes"], -f["kg"]))
    conteo, kg = {}, {}
    for f in filas:
        conteo[f["urgencia"]] = conteo.get(f["urgencia"], 0) + 1
        kg[f["urgencia"]] = round(kg.get(f["urgencia"], 0) + f["kg"], 1)
    no_aptos = [f for f in filas if f["urgencia"] == "caducado"]
    vigentes = [f for f in filas if f["urgencia"] != "caducado"]
    return {
        "fecha": hoy.isoformat(),
        "lotes_por_urgencia": conteo,
        "kg_por_urgencia": kg,
        "lotes_mas_urgentes": vigentes[:max_lotes],
        "caducados_o_no_aptos": no_aptos[:30],
        "sin_fecha_estimados_urgentes": [f for f in vigentes if f["estimado"] and f["dias_restantes"] <= 3][:15],
    }


def consultar_vida_util_tipica(producto: str) -> dict:
    """Devuelve la vida útil típica de un producto (días a temperatura ambiente y en frío)."""
    info = info_producto(producto)
    if info is None:
        return {"encontrado": False, "producto": producto,
                "recomendacion": "Producto fuera del catálogo: tratar como urgente y pedir inspección al almacén."}
    return {"encontrado": True, **info}


def consultar_estado_en_almacen(lote_id: str) -> dict:
    """Pregunta al almacén por un lote: estado reportado, refrigeración, fecha de entrada y notas."""
    for l in cargar_inventario():
        if l["lote_id"] == lote_id:
            return {k: l[k] for k in ("lote_id", "producto", "kg_disponible", "fecha_entrada",
                                      "refrigerado", "estado", "fecha_caducidad", "nota")}
    return {"error": f"No existe el lote {lote_id}"}


def marcar_lote(lote_id: str, estado: str, nota: str) -> dict:
    """Actualiza el estado de un lote en el inventario (p. ej. marcarlo URGENTE o no apto).

    Args:
        lote_id: identificador del lote.
        estado: bueno, regular, malo o desconocido. Usa "malo" para retirarlo de la distribución.
        nota: explicación breve (se agrega a la nota del lote).
    """
    estado = estado.lower().strip()
    if estado not in ESTADOS_VALIDOS:
        return {"error": f"estado inválido; usa uno de {sorted(ESTADOS_VALIDOS)}"}
    lotes = cargar_inventario()
    for l in lotes:
        if l["lote_id"] == lote_id:
            l["estado"] = estado
            l["nota"] = (l.get("nota", "") + f" | {fecha_hoy()}: {nota}").strip(" |")
            guardar_inventario(lotes)
            return {"ok": True, "lote_id": lote_id, "estado": estado}
    return {"error": f"No existe el lote {lote_id}"}


def registrar_lote(producto: str, kg: float, refrigerado: bool, estado: str = "bueno",
                   fecha_caducidad: str = "", donante: str = "") -> dict:
    """Registra un lote donado nuevo en el inventario.

    Args:
        producto: nombre del producto.
        kg: kilos donados.
        refrigerado: si llegó/se guardó en frío.
        estado: bueno, regular, malo o desconocido.
        fecha_caducidad: AAAA-MM-DD si la trae; vacío si no.
        donante: quién lo donó.
    """
    if kg <= 0:
        return {"error": "kg debe ser mayor a 0"}
    if fecha_caducidad:
        try:
            date.fromisoformat(fecha_caducidad)
        except ValueError:
            return {"error": "fecha_caducidad debe tener formato AAAA-MM-DD"}
    info = info_producto(producto) or {"categoria": "desconocida", "conservacion": "frio"}
    lotes = cargar_inventario()
    nuevo_id = f"L-N{len(lotes) + 1:05d}"
    lotes.append({
        "lote_id": nuevo_id, "producto": producto, "categoria": info["categoria"],
        "conservacion": info["conservacion"], "kg_disponible": round(kg, 1),
        "fecha_entrada": fecha_hoy().isoformat(), "refrigerado": refrigerado,
        "estado": estado if estado in ESTADOS_VALIDOS else "desconocido",
        "fecha_caducidad": fecha_caducidad, "donante": donante, "nota": "",
    })
    guardar_inventario(lotes)
    v = vida_util_restante(lotes[-1], fecha_hoy())
    return {"ok": True, "lote_id": nuevo_id, **v}


HERRAMIENTAS = [resumen_lotes_urgentes, consultar_vida_util_tipica, consultar_estado_en_almacen,
                marcar_lote, registrar_lote]
