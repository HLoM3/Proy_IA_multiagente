"""Acceso a los datos (CSV en banco_alimentos/datos).

Cada agente sólo recibe las herramientas que usan las funciones que le corresponden:
- Inventario: lee y escribe inventario.csv
- Necesidades: lee instituciones.csv, entregas.csv, carencia_entidad.csv
- Asignador / Verificador: sólo lectura
- La escritura de salidas ocurre en ejecucion.py, únicamente con aprobación humana.
"""
import csv
from pathlib import Path

from .config import DIR_DATOS

_BOOL = {"true": True, "1": True, "si": True, "sí": True, "false": False, "0": False, "no": False, "": False}


def _leer(nombre: str) -> list[dict]:
    ruta = DIR_DATOS / nombre
    if not ruta.exists():
        raise FileNotFoundError(
            f"No existe {ruta}. Ejecuta primero: python generar_datos.py"
        )
    with open(ruta, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _escribir(nombre: str, filas: list[dict], campos: list[str] | None = None, ruta: Path | None = None):
    ruta = ruta or (DIR_DATOS / nombre)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    campos = campos or (list(filas[0].keys()) if filas else [])
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas)


def _num(v, tipo=float):
    return tipo(v) if v not in (None, "") else tipo(0)


# ---------- Inventario ----------
CAMPOS_INVENTARIO = [
    "lote_id", "producto", "categoria", "conservacion", "kg_disponible", "fecha_entrada",
    "refrigerado", "estado", "fecha_caducidad", "donante", "nota",
]


def cargar_inventario() -> list[dict]:
    lotes = _leer("inventario.csv")
    for l in lotes:
        l["kg_disponible"] = _num(l["kg_disponible"])
        l["refrigerado"] = _BOOL[str(l["refrigerado"]).lower()]
    return lotes


def guardar_inventario(lotes: list[dict]):
    _escribir("inventario.csv", lotes, CAMPOS_INVENTARIO)


# ---------- Instituciones ----------
def cargar_instituciones() -> list[dict]:
    inst = _leer("instituciones.csv")
    for i in inst:
        for c in ("personas_atendidas",):
            i[c] = _num(i[c], int)
        for c in ("pct_ninos", "pct_adultos_mayores", "capacidad_frio_kg", "consumo_diario_kg", "carencia_zona_pct"):
            i[c] = _num(i[c])
        for c in ("refrigeracion", "cocina_mismo_dia"):
            i[c] = _BOOL[str(i[c]).lower()]
    return inst


def cargar_entregas() -> list[dict]:
    ent = _leer("entregas.csv")
    for e in ent:
        e["kg"] = _num(e["kg"])
    return ent


def cargar_carencia() -> list[dict]:
    car = _leer("carencia_entidad.csv")
    for c in car:
        c["carencia_alimentacion_pct"] = _num(c["carencia_alimentacion_pct"])
    return car


# ---------- Flota ----------
def cargar_flota() -> list[dict]:
    flota = _leer("flota.csv")
    for v in flota:
        v["capacidad_kg"] = _num(v["capacidad_kg"])
        v["max_paradas"] = _num(v["max_paradas"], int)
        v["refrigerado"] = _BOOL[str(v["refrigerado"]).lower()]
    return flota


def por_id(filas: list[dict], campo: str) -> dict:
    return {f[campo]: f for f in filas}
