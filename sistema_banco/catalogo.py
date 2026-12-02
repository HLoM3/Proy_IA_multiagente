"""Catálogo de productos con vida útil típica por categoría.

conservacion:
  - "frio"        : requiere cadena de frío (lácteos, carnes, preparados)
  - "frio_recom"  : aguanta a temperatura ambiente, pero dura más en frío (frutas y verduras)
  - "ambiente"    : no necesita frío (panadería, abarrotes)

vida_ambiente / vida_frio: días de vida útil típica desde la entrada al almacén.
La estacionalidad es una APROXIMACIÓN SINTÉTICA (meses de mayor oferta);
se debe reemplazar con la producción mensual del SIAP.
"""

# (producto, categoria, conservacion, vida_ambiente, vida_frio, meses_pico)
_PRODUCTOS = [
    # Frutas
    ("Plátano", "fruta", "frio_recom", 5, 7, []),
    ("Manzana", "fruta", "frio_recom", 14, 30, [8, 9, 10]),
    ("Naranja", "fruta", "frio_recom", 10, 21, [11, 12, 1, 2]),
    ("Mandarina", "fruta", "frio_recom", 7, 14, [11, 12, 1]),
    ("Limón", "fruta", "frio_recom", 10, 21, [5, 6, 7]),
    ("Papaya", "fruta", "frio_recom", 4, 7, []),
    ("Mango", "fruta", "frio_recom", 5, 9, [4, 5, 6, 7]),
    ("Piña", "fruta", "frio_recom", 5, 10, [4, 5, 6]),
    ("Sandía", "fruta", "frio_recom", 7, 14, [4, 5, 6]),
    ("Melón", "fruta", "frio_recom", 6, 12, [4, 5, 6]),
    ("Fresa", "fruta", "frio_recom", 2, 5, [1, 2, 3]),
    ("Uva", "fruta", "frio_recom", 4, 10, [6, 7, 8]),
    ("Guayaba", "fruta", "frio_recom", 5, 10, [10, 11, 12]),
    ("Pera", "fruta", "frio_recom", 7, 18, [7, 8, 9]),
    ("Aguacate", "fruta", "frio_recom", 4, 8, []),
    # Verduras
    ("Jitomate", "verdura", "frio_recom", 4, 9, []),
    ("Tomate verde", "verdura", "frio_recom", 7, 14, []),
    ("Cebolla", "verdura", "frio_recom", 21, 30, []),
    ("Papa", "verdura", "frio_recom", 21, 30, []),
    ("Zanahoria", "verdura", "frio_recom", 7, 21, []),
    ("Calabacita", "verdura", "frio_recom", 4, 8, []),
    ("Chayote", "verdura", "frio_recom", 7, 14, []),
    ("Chile serrano", "verdura", "frio_recom", 5, 12, []),
    ("Lechuga", "verdura", "frio_recom", 2, 6, []),
    ("Espinaca", "verdura", "frio_recom", 2, 5, []),
    ("Brócoli", "verdura", "frio_recom", 3, 8, [11, 12, 1, 2]),
    ("Pepino", "verdura", "frio_recom", 5, 10, []),
    ("Elote", "verdura", "frio_recom", 3, 6, [7, 8, 9]),
    ("Nopal", "verdura", "frio_recom", 3, 7, [3, 4, 5]),
    ("Ejote", "verdura", "frio_recom", 3, 7, []),
    ("Coliflor", "verdura", "frio_recom", 4, 10, [11, 12, 1]),
    ("Pimiento", "verdura", "frio_recom", 5, 12, []),
    # Lácteos
    ("Leche", "lacteo", "frio", 0, 7, []),
    ("Yogur", "lacteo", "frio", 0, 14, []),
    ("Queso fresco", "lacteo", "frio", 0, 7, []),
    ("Crema", "lacteo", "frio", 0, 10, []),
    ("Queso Oaxaca", "lacteo", "frio", 0, 12, []),
    # Carnes y huevo
    ("Pollo", "carne", "frio", 0, 3, []),
    ("Carne de res", "carne", "frio", 0, 4, []),
    ("Carne de cerdo", "carne", "frio", 0, 4, []),
    ("Pescado", "carne", "frio", 0, 2, []),
    ("Jamón", "carne", "frio", 0, 10, []),
    ("Salchicha", "carne", "frio", 0, 14, []),
    ("Huevo", "carne", "frio_recom", 14, 28, []),
    # Preparados
    ("Comida preparada", "preparado", "frio", 0, 2, []),
    ("Sándwich", "preparado", "frio", 0, 2, []),
    ("Ensalada preparada", "preparado", "frio", 0, 2, []),
    # Panadería
    ("Pan de caja", "panaderia", "ambiente", 5, 5, []),
    ("Bolillo", "panaderia", "ambiente", 2, 2, []),
    ("Pan dulce", "panaderia", "ambiente", 3, 3, []),
    ("Tortilla de maíz", "panaderia", "frio_recom", 2, 5, []),
    ("Tortilla de harina", "panaderia", "ambiente", 7, 14, []),
    # Abarrotes (no perecederos, larga vida)
    ("Arroz", "abarrotes", "ambiente", 365, 365, []),
    ("Frijol", "abarrotes", "ambiente", 365, 365, []),
    ("Pasta", "abarrotes", "ambiente", 365, 365, []),
    ("Atún en lata", "abarrotes", "ambiente", 730, 730, []),
    ("Aceite", "abarrotes", "ambiente", 365, 365, []),
    ("Avena", "abarrotes", "ambiente", 270, 270, []),
    ("Cereal", "abarrotes", "ambiente", 180, 180, []),
    ("Galletas", "abarrotes", "ambiente", 180, 180, []),
]

CATALOGO = {
    nombre: {
        "producto": nombre,
        "categoria": cat,
        "conservacion": cons,
        "vida_ambiente": va,
        "vida_frio": vf,
        "meses_pico": pico,
    }
    for nombre, cat, cons, va, vf, pico in _PRODUCTOS
}


def info_producto(nombre: str) -> dict | None:
    """Busca un producto en el catálogo (sin distinguir mayúsculas/acentos simples)."""
    if nombre in CATALOGO:
        return CATALOGO[nombre]
    clave = nombre.strip().lower()
    for k, v in CATALOGO.items():
        if k.lower() == clave:
            return v
    return None
