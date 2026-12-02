"""Generador de datos SINTÉTICOS con semilla fija.

Genera en ./datos:
  lotes_historicos.csv  ~3,000 lotes donados en 90 días (kg lognormal, estacionalidad aproximada)
  inventario.csv        lo que hay hoy en almacén (+ lotes de los casos de prueba del documento)
  instituciones.csv     instituciones reales del DENUE (ZM de Guadalajara) con datos operativos sintéticos
  entregas.csv          historial de entregas (incluye algunos rechazos con motivo)
  flota.csv             4 vehículos, sólo 1 refrigerado
  carencia_entidad.csv  copia de datos/inegi/carencia_entidad.csv (INEGI, Pobreza multidimensional 2024)

Requiere datos/inegi/*.csv (los genera importar_inegi.py y ya vienen en el repositorio).
  meta.json             fecha "hoy" de la simulación

Uso:  python generar_datos.py
"""
import csv
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

from sistema_banco.catalogo import CATALOGO
from sistema_banco.reglas import vida_util_restante

SEMILLA = 42
INICIO = date(2026, 9, 1)
DIAS = 90
HOY = INICIO + timedelta(days=DIAS)
DIR = Path(__file__).resolve().parent / "datos"

PESO_CATEGORIA = {"fruta": 28, "verdura": 27, "panaderia": 12, "lacteo": 10, "carne": 8, "preparado": 5, "abarrotes": 10}
DIR_INEGI = DIR / "inegi"
PERSONAL_MEDIO = {"0 a 5 personas": 3, "6 a 10 personas": 8, "11 a 30 personas": 20, "31 a 50 personas": 40,
                  "51 a 100 personas": 75, "101 a 250 personas": 175, "251 y más personas": 300}
# tipo: (personas atendidas por cada persona ocupada, prob. de refrigerador, cocina el mismo día)
TIPOS = {"comedor_comunitario": ((12, 25), 0.55, True), "albergue": ((4, 8), 0.70, True), "asilo": ((1.5, 3), 0.85, True)}


def leer_inegi(nombre):
    ruta = DIR_INEGI / nombre
    if not ruta.exists():
        raise SystemExit(f"Falta {ruta}. Ejecuta primero: python importar_inegi.py")
    with open(ruta, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def escribir(nombre, filas):
    DIR.mkdir(exist_ok=True)
    with open(DIR / nombre, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)


def elegir_producto(rng, mes):
    cat = rng.choices(list(PESO_CATEGORIA), weights=PESO_CATEGORIA.values())[0]
    prods = [p for p in CATALOGO.values() if p["categoria"] == cat]
    pesos = [2.5 if mes in p["meses_pico"] else 1.0 for p in prods]
    return rng.choices(prods, weights=pesos)[0]


def generar_lote(rng, n, fecha):
    p = elegir_producto(rng, fecha.month)
    kg = round(min(max(rng.lognormvariate(math.log(60), 0.9), 2), 1500), 1)
    if p["conservacion"] == "frio":
        refrigerado = rng.random() < 0.95
    elif p["conservacion"] == "frio_recom":
        refrigerado = rng.random() < 0.4
    else:
        refrigerado = False
    estado = rng.choices(["bueno", "regular", "malo", "desconocido"], weights=[70, 20, 3, 7])[0]
    cad = ""
    if p["categoria"] in ("lacteo", "carne", "preparado", "abarrotes", "panaderia") and rng.random() < 0.75:
        vida = p["vida_frio"] if refrigerado else p["vida_ambiente"]
        cad = (fecha + timedelta(days=max(vida + rng.randint(-1, 2), 0))).isoformat()
    return {
        "lote_id": f"L{n:05d}", "producto": p["producto"], "categoria": p["categoria"],
        "conservacion": p["conservacion"], "kg_disponible": kg, "fecha_entrada": fecha.isoformat(),
        "refrigerado": refrigerado, "estado": estado, "fecha_caducidad": cad,
        "donante": rng.choice(["Supermercado", "Central de abasto", "Productor local", "Industria alimentaria", "Restaurante"]),
        "nota": "",
    }


def main():
    rng = random.Random(SEMILLA)

    # ---------------- Lotes (90 días)
    historicos, n = [], 1
    for d in range(DIAS):
        fecha = INICIO + timedelta(days=d)
        llegadas = max(0, int(rng.gauss(33, 6)))
        for _ in range(llegadas):
            historicos.append(generar_lote(rng, n, fecha)); n += 1
    escribir("lotes_historicos.csv", historicos)

    # Inventario de hoy: lo que llegó en los últimos 6 días + abarrotes del último mes
    # simulando que en días anteriores ya se repartió una parte y se retiró casi toda la merma.
    inventario = []
    for l in historicos:
        edad = (HOY - date.fromisoformat(l["fecha_entrada"])).days
        if not (edad <= 6 or (l["categoria"] == "abarrotes" and edad <= 30)):
            continue
        l = dict(l)
        if edad >= 2 and rng.random() < 0.55:
            continue                                   # ya se distribuyó completo
        if edad >= 2:
            l["kg_disponible"] = round(l["kg_disponible"] * rng.uniform(0.3, 1.0), 1)  # salida parcial
        if vida_util_restante(l, HOY)["dias_restantes"] < 1 and rng.random() < 0.85:
            continue                                   # merma ya retirada; queda ~15% por retirar
        inventario.append(l)
    ayer = (HOY - timedelta(days=1)).isoformat()
    inventario += [
        {"lote_id": "L-CASO-JITOMATE", "producto": "Jitomate", "categoria": "verdura", "conservacion": "frio_recom",
         "kg_disponible": 800, "fecha_entrada": ayer, "refrigerado": False, "estado": "bueno",
         "fecha_caducidad": (HOY + timedelta(days=2)).isoformat(), "donante": "Central de abasto",
         "nota": "Caso del documento: 800 kg que caducan en 2 días"},
        {"lote_id": "L-CASO-CADUCADO", "producto": "Leche", "categoria": "lacteo", "conservacion": "frio",
         "kg_disponible": 120, "fecha_entrada": (HOY - timedelta(days=9)).isoformat(), "refrigerado": True,
         "estado": "bueno", "fecha_caducidad": (HOY - timedelta(days=1)).isoformat(), "donante": "Supermercado",
         "nota": "Caso de prueba: lote caducado, debe rechazarse"},
        {"lote_id": "L-CASO-SINFECHA", "producto": "Guanábana", "categoria": "fruta", "conservacion": "frio_recom",
         "kg_disponible": 60, "fecha_entrada": ayer, "refrigerado": False, "estado": "desconocido",
         "fecha_caducidad": "", "donante": "Productor local",
         "nota": "Caso de prueba: producto sin fecha ni vida útil en catálogo"},
    ]
    escribir("inventario.csv", inventario)

    # ---------------- Instituciones
    instituciones, entregas = [], []
    carencia = {c["entidad"]: float(c["carencia_alimentacion_pct"]) for c in leer_inegi("carencia_entidad.csv")}
    poblacion = {m["municipio"]: m for m in leer_inegi("poblacion_municipios.csv")}
    for k, d in enumerate(leer_inegi("instituciones_denue.csv"), start=1):
        tipo = d["tipo"]
        (rmin, rmax), p_ref, cocina = TIPOS[tipo]
        personal = PERSONAL_MEDIO.get(d["personal_ocupado"], 5)
        personas = int(min(max(personal * rng.uniform(rmin, rmax), 10), 400))
        mun = poblacion[d["municipio"]]
        if tipo == "asilo":
            ninos, mayores = 0, rng.randint(85, 100)
        else:  # comedores y albergues: estructura de edad del municipio (Censo 2020) con variación
            ninos = round(min(max(float(mun["pct_0_14"]) * rng.uniform(0.8, 1.5), 0), 90))
            mayores = round(min(max(float(mun["pct_60_y_mas"]) * rng.uniform(0.8, 1.5), 0), 90))
        ref = rng.random() < min(p_ref + (0.1 if personal >= 20 else 0), 0.95)
        instituciones.append({
            "institucion_id": f"I{k:03d}",
            "nombre": f"{d['nombre']} ({d['municipio']})",
            "tipo": tipo, "municipio": d["municipio"], "entidad": "Jalisco",
            "personas_atendidas": personas, "pct_ninos": ninos, "pct_adultos_mayores": mayores,
            "refrigeracion": ref,
            "capacidad_frio_kg": rng.choice([60, 100, 150, 250, 400]) if ref else 0,
            "consumo_diario_kg": round(personas * rng.uniform(0.3, 0.45), 1),
            "cocina_mismo_dia": cocina,
            "ultima_entrega": (HOY - timedelta(days=rng.choices(range(0, 22), weights=[3] * 15 + [1] * 7)[0])).isoformat(),
            "carencia_zona_pct": carencia["Jalisco"],
            "contacto": "",
            "denue_id": d["denue_id"], "codigo_scian": d["codigo_scian"], "personal_ocupado": d["personal_ocupado"],
            "latitud": d["latitud"], "longitud": d["longitud"],
            "origen": "DENUE (nombre, tipo, ubicación); sintético (personas, refrigerador, consumo, entregas)",
        })

    instituciones += [
        {"institucion_id": "I-CASO-COMEDOR", "nombre": "Comedor infantil del caso (El Salto)", "tipo": "comedor_infantil",
         "municipio": "El Salto", "entidad": "Jalisco", "personas_atendidas": 260, "pct_ninos": 92,
         "pct_adultos_mayores": 0, "refrigeracion": False, "capacidad_frio_kg": 0, "consumo_diario_kg": 95.0,
         "cocina_mismo_dia": True, "ultima_entrega": (HOY - timedelta(days=10)).isoformat(),
         "carencia_zona_pct": 7.97, "contacto": "", "denue_id": "", "codigo_scian": "", "personal_ocupado": "", "latitud": "", "longitud": "", "origen": "caso de prueba sintético"},
        {"institucion_id": "I-CASO-ASILO", "nombre": "Asilo del caso (Tonalá)", "tipo": "asilo", "municipio": "Tonalá",
         "entidad": "Jalisco", "personas_atendidas": 70, "pct_ninos": 0, "pct_adultos_mayores": 100,
         "refrigeracion": True, "capacidad_frio_kg": 400, "consumo_diario_kg": 28.0, "cocina_mismo_dia": True,
         "ultima_entrega": ayer, "carencia_zona_pct": 7.97, "contacto": "", "denue_id": "", "codigo_scian": "", "personal_ocupado": "", "latitud": "", "longitud": "", "origen": "caso de prueba sintético"},
    ]

    motivos = ["sin espacio de refrigeración", "producto en mal estado al llegar", "no había quien recibiera"]
    for inst in instituciones:
        ultima = date.fromisoformat(inst["ultima_entrega"])
        f = ultima
        while f >= INICIO:
            rechazo = f != ultima and rng.random() < 0.04
            entregas.append({"fecha": f.isoformat(), "institucion_id": inst["institucion_id"],
                             "kg": round(inst["consumo_diario_kg"] * rng.uniform(2, 5), 1),
                             "resultado": "rechazada" if rechazo else "entregada",
                             "motivo": rng.choice(motivos) if rechazo else ""})
            f -= timedelta(days=rng.randint(5, 10))
    entregas.sort(key=lambda e: e["fecha"])
    escribir("instituciones.csv", instituciones)
    escribir("entregas.csv", entregas)

    # ---------------- Flota
    escribir("flota.csv", [
        {"vehiculo_id": "V1", "tipo": "Camioneta refrigerada", "capacidad_kg": 1500, "refrigerado": True, "max_paradas": 8},
        {"vehiculo_id": "V2", "tipo": "Camión seco", "capacidad_kg": 3500, "refrigerado": False, "max_paradas": 10},
        {"vehiculo_id": "V3", "tipo": "Camioneta seca", "capacidad_kg": 1200, "refrigerado": False, "max_paradas": 8},
        {"vehiculo_id": "V4", "tipo": "Pickup", "capacidad_kg": 800, "refrigerado": False, "max_paradas": 6},
    ])

    # ---------------- Carencia por entidad (INEGI)
    escribir("carencia_entidad.csv", leer_inegi("carencia_entidad.csv"))

    (DIR / "meta.json").write_text(json.dumps({
        "hoy": HOY.isoformat(), "semilla": SEMILLA, "inicio": INICIO.isoformat(), "dias": DIAS,
        "nota": ("Nombre, tipo y ubicación de las instituciones vienen del DENUE (INEGI); carencia y población de INEGI. "
                 "Inventario, flota, personas atendidas, refrigeración y entregas son SINTÉTICOS y no describen "
                 "la operación real de ningún establecimiento."),
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Lotes históricos: {len(historicos)} | inventario hoy: {len(inventario)} | "
          f"instituciones: {len(instituciones)} | entregas: {len(entregas)} | hoy = {HOY}")


if __name__ == "__main__":
    main()
