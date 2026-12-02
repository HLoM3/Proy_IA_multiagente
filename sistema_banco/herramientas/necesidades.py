"""Herramientas del agente de NECESIDADES (padrón de instituciones y datos de INEGI; no toca inventario).
Responsable: Coordinador(a) de atención a instituciones."""
from ..config import DIAS_MAX_SIN_ENTREGA, fecha_hoy
from ..datos import _leer, cargar_carencia, cargar_entregas, cargar_instituciones
from ..reglas import prioridad_institucion, rechazos_recientes


def resumen_instituciones_prioritarias(max_instituciones: int = 15) -> dict:
    """Ordena las instituciones por prioridad (puntaje calculado en código).

    El puntaje combina carencia alimentaria de la zona, población vulnerable (niños y
    adultos mayores), personas atendidas y días sin entrega (más de 14 días suma +20).

    Returns:
        Las instituciones más prioritarias, TODAS las que llevan más de 14 días sin
        entrega, las que no tienen refrigerador y las que rechazaron entregas recientemente.
    """
    hoy = fecha_hoy()
    entregas = cargar_entregas()
    filas = []
    for i in cargar_instituciones():
        p = prioridad_institucion(i, hoy)
        rech = rechazos_recientes(i["institucion_id"], entregas, hoy)
        filas.append({
            "institucion_id": i["institucion_id"], "nombre": i["nombre"], "tipo": i["tipo"],
            "municipio": i["municipio"], "personas": i["personas_atendidas"],
            "pct_ninos": i["pct_ninos"], "pct_adultos_mayores": i["pct_adultos_mayores"],
            "refrigeracion": i["refrigeracion"], "capacidad_frio_kg": i["capacidad_frio_kg"],
            "consumo_diario_kg": i["consumo_diario_kg"], "cocina_mismo_dia": i["cocina_mismo_dia"],
            "carencia_zona_pct": i["carencia_zona_pct"], **p,
            "rechazo_reciente": rech[-1]["motivo"] if rech else "",
        })
    filas.sort(key=lambda f: -f["puntaje"])
    return {
        "fecha": hoy.isoformat(),
        "total_instituciones": len(filas),
        "mas_prioritarias": filas[:max_instituciones],
        f"mas_de_{DIAS_MAX_SIN_ENTREGA}_dias_sin_entrega": [f for f in filas if f["equidad_vencida"]],
        "sin_refrigerador": sum(1 for f in filas if not f["refrigeracion"]),
        "con_rechazo_reciente": [{"institucion_id": f["institucion_id"], "nombre": f["nombre"], "motivo": f["rechazo_reciente"]}
                                 for f in filas if f["rechazo_reciente"]],
    }


def consultar_historial_entregas(institucion_id: str) -> dict:
    """Historial de entregas de una institución (incluye rechazos y su motivo)."""
    hist = [e for e in cargar_entregas() if e["institucion_id"] == institucion_id]
    if not hist:
        return {"error": f"Sin historial para {institucion_id}"}
    return {"institucion_id": institucion_id, "ultimas_entregas": hist[-8:],
            "rechazos": [e for e in hist if e["resultado"] == "rechazada"]}


def consultar_carencia_entidad(entidad: str) -> dict:
    """Porcentaje y miles de personas con carencia por acceso a la alimentación nutritiva y de calidad
    en una entidad (o "Nacional"), INEGI, Pobreza multidimensional 2024."""
    for c in cargar_carencia():
        if c["entidad"].lower() == entidad.lower():
            return c
    return {"error": f"Sin dato para {entidad}", "disponibles": [c["entidad"] for c in cargar_carencia()]}


def consultar_poblacion_municipio(municipio: str) -> dict:
    """Población total y % de niños (0-14) y adultos mayores (60+) de un municipio de Jalisco (INEGI, Censo 2020)."""
    filas = _leer("inegi/poblacion_municipios.csv")
    for m in filas:
        if m["municipio"].lower() == municipio.strip().lower():
            return m
    return {"error": f"Sin dato para {municipio}"}


HERRAMIENTAS = [resumen_instituciones_prioritarias, consultar_historial_entregas, consultar_carencia_entidad,
                consultar_poblacion_municipio]
