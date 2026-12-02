"""Generador de datos SINTÉTICOS con semilla fija.

Genera en ./datos:
  lotes_historicos.csv  ~3,000 lotes donados en 90 días (kg lognormal, estacionalidad aproximada)
  inventario.csv        lo que hay hoy en almacén (+ lotes de los casos de prueba del documento)
  instituciones.csv     80 instituciones receptoras de una ciudad piloto (sintéticas)
  entregas.csv          historial de entregas (incluye algunos rechazos con motivo)
  flota.csv             4 vehículos, sólo 1 refrigerado
  carencia_entidad.csv  marcador de posición: reemplazar con INEGI, Medición de la pobreza 2024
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
MUNICIPIOS = {  # ciudad piloto: municipio -> carencia de la zona (%), SINTÉTICO hasta tener datos oficiales
    "Guadalajara": 11.0, "Zapopan": 9.5, "San Pedro Tlaquepaque": 15.5,
    "Tonalá": 18.0, "Tlajomulco de Zúñiga": 16.5, "El Salto": 21.0,
}
TIPOS = {
    # tipo: (peso, rango personas, %niños, %adultos mayores, prob refrigerador, cocina mismo día)
    "comedor_infantil": (30, (40, 250), (70, 95), (0, 5), 0.35, True),
    "comedor_comunitario": (30, (60, 300), (20, 40), (10, 30), 0.55, True),
    "albergue": (20, (20, 120), (10, 40), (5, 20), 0.70, True),
    "asilo": (20, (15, 90), (0, 0), (85, 100), 0.85, True),
}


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
    tipos = list(TIPOS)
    for k in range(1, 81):
        tipo = rng.choices(tipos, weights=[TIPOS[t][0] for t in tipos])[0]
        _, (pmin, pmax), (nmin, nmax), (amin, amax), p_ref, cocina = TIPOS[tipo]
        mun = rng.choice(list(MUNICIPIOS))
        personas = rng.randint(pmin, pmax)
        ref = rng.random() < p_ref
        inst = {
            "institucion_id": f"I{k:03d}",
            "nombre": f"{tipo.replace('_', ' ').capitalize()} {k:03d} ({mun})",
            "tipo": tipo, "municipio": mun, "entidad": "Jalisco",
            "personas_atendidas": personas,
            "pct_ninos": rng.randint(nmin, nmax), "pct_adultos_mayores": rng.randint(amin, amax),
            "refrigeracion": ref,
            "capacidad_frio_kg": rng.choice([60, 100, 150, 250, 400]) if ref else 0,
            "consumo_diario_kg": round(personas * rng.uniform(0.3, 0.45), 1),
            "cocina_mismo_dia": cocina,
            "ultima_entrega": (HOY - timedelta(days=rng.choices(range(0, 22), weights=[3] * 15 + [1] * 7)[0])).isoformat(),
            "carencia_zona_pct": round(MUNICIPIOS[mun] + rng.uniform(-3, 3), 1),
            "contacto": f"contacto_{k:03d}@ejemplo.org",
        }
        instituciones.append(inst)

    instituciones += [
        {"institucion_id": "I-CASO-COMEDOR", "nombre": "Comedor infantil del caso (El Salto)", "tipo": "comedor_infantil",
         "municipio": "El Salto", "entidad": "Jalisco", "personas_atendidas": 260, "pct_ninos": 92,
         "pct_adultos_mayores": 0, "refrigeracion": False, "capacidad_frio_kg": 0, "consumo_diario_kg": 95.0,
         "cocina_mismo_dia": True, "ultima_entrega": (HOY - timedelta(days=10)).isoformat(),
         "carencia_zona_pct": 24.0, "contacto": "comedor_caso@ejemplo.org"},
        {"institucion_id": "I-CASO-ASILO", "nombre": "Asilo del caso (Tonalá)", "tipo": "asilo", "municipio": "Tonalá",
         "entidad": "Jalisco", "personas_atendidas": 70, "pct_ninos": 0, "pct_adultos_mayores": 100,
         "refrigeracion": True, "capacidad_frio_kg": 400, "consumo_diario_kg": 28.0, "cocina_mismo_dia": True,
         "ultima_entrega": ayer, "carencia_zona_pct": 18.0, "contacto": "asilo_caso@ejemplo.org"},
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

    # ---------------- Carencia (marcador de posición)
    escribir("carencia_entidad.csv", [
        {"entidad": "Nacional", "carencia_alimentacion_pct": 14.4,
         "fuente": "INEGI, Medición de la pobreza 2024 (cifra citada en el documento)"},
        {"entidad": "Jalisco", "carencia_alimentacion_pct": 15.0,
         "fuente": "SINTÉTICO - reemplazar con INEGI, Medición de la pobreza 2024"},
    ])

    (DIR / "meta.json").write_text(json.dumps({
        "hoy": HOY.isoformat(), "semilla": SEMILLA, "inicio": INICIO.isoformat(), "dias": DIAS,
        "nota": "Datos sintéticos. Instituciones, inventario y flota no corresponden a organizaciones reales.",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Lotes históricos: {len(historicos)} | inventario hoy: {len(inventario)} | "
          f"instituciones: {len(instituciones)} | entregas: {len(entregas)} | hoy = {HOY}")


if __name__ == "__main__":
    main()
