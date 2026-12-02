"""Convierte las fuentes públicas de INEGI (datos/fuentes/, no se suben a git) en CSV pequeños
que sí se versionan en datos/inegi/ y que usa generar_datos.py.

Fuentes (descargar en datos/fuentes/):
  pm_ef_2024.xlsx          INEGI, Pobreza multidimensional 2024, tabulado "Entidad federativa"
      https://www.inegi.org.mx/contenidos/desarrollosocial/pm/tabulados/pm_ef_2024.xlsx
  iter_14_cpv2020_csv.zip  INEGI, Censo 2020, Principales resultados por localidad (ITER), Jalisco
      https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/iter/iter_14_cpv2020_csv.zip
  denue_14_csv.zip         INEGI, DENUE, Jalisco
      https://www.inegi.org.mx/contenidos/masiva/denue/denue_14_csv.zip

Salidas (datos/inegi/):
  carencia_entidad.csv        % y miles de personas con carencia por acceso a la alimentación, 2024
  poblacion_municipios.csv    población total, % 0-14 años y % 60+ por municipio de Jalisco
  instituciones_denue.csv     comedores comunitarios, asilos y refugios de la ciudad piloto

Uso:  python importar_inegi.py
"""
import csv
import io
import sys
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
FUENTES = RAIZ / "datos" / "fuentes"
SALIDA = RAIZ / "datos" / "inegi"

# Ciudad piloto: Zona Metropolitana de Guadalajara (municipios principales)
MUNICIPIOS_PILOTO = {"Guadalajara", "Zapopan", "San Pedro Tlaquepaque", "Tonalá",
                     "Tlajomulco de Zúñiga", "El Salto"}

# Claves SCIAN 2023 de asistencia social que reciben alimentos
SCIAN = {
    "624211": "comedor_comunitario", "624212": "comedor_comunitario",   # servicios de alimentación comunitarios
    "623311": "asilo", "623312": "asilo",                               # asilos y residencias para ancianos
    "624221": "albergue", "624222": "albergue",                         # refugios temporales comunitarios
}

INDICADOR_ALIMENTACION = "Carencia por acceso a la alimentación nutritiva y de calidad"


def escribir(nombre, filas):
    SALIDA.mkdir(parents=True, exist_ok=True)
    with open(SALIDA / nombre, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    print(f"  {nombre}: {len(filas)} filas")


def carencia_por_entidad():
    import openpyxl
    wb = openpyxl.load_workbook(FUENTES / "pm_ef_2024.xlsx", read_only=True, data_only=True)
    filas = []
    for ws in wb.worksheets:
        if ws.title == "Índice" or ws.title.startswith(("IP ", "Gráfica")):
            continue
        entidad, unidad = None, ""
        for r in ws.iter_rows(values_only=True):
            v = [c for c in r if c is not None and c != ""]
            if not v:
                continue
            texto = str(v[0]).strip()
            if texto.startswith("(") and "personas" in texto:
                unidad = "millones" if "millones" in texto else "miles"
            if texto == INDICADOR_ALIMENTACION and len(v) >= 11:
                # columnas: indicador, población 2016..2024, porcentaje 2016..2024, ...
                personas = float(v[5]) * (1000 if unidad == "millones" else 1)
                filas.append({"entidad": entidad, "carencia_alimentacion_pct": round(float(v[10]), 2),
                              "personas_miles": round(personas, 1),
                              "fuente": "INEGI, Pobreza multidimensional 2024 (pm_ef_2024.xlsx)"})
                break
            if entidad is None and texto not in ("INEGI. Pobreza Multidimensional (PM) 2024", "Indicadores de pobreza"):
                entidad = "Nacional" if texto == "Estados Unidos Mexicanos" else texto
    escribir("carencia_entidad.csv", filas)
    return filas


def poblacion_municipios():
    z = zipfile.ZipFile(FUENTES / "iter_14_cpv2020_csv.zip")
    nombre = next(n for n in z.namelist() if n.endswith(".csv") and "conjunto_de_datos" in n)
    r = csv.DictReader(io.TextIOWrapper(z.open(nombre), encoding="utf-8-sig"))
    filas = []
    for row in r:
        if row["LOC"] != "0000" or row["MUN"] == "000":
            continue  # sólo totales municipales
        tot = int(row["POBTOT"])
        filas.append({"cve_mun": row["MUN"], "municipio": row["NOM_MUN"], "poblacion_total": tot,
                      "pct_0_14": round(100 * int(row["POB0_14"]) / tot, 1),
                      "pct_60_y_mas": round(100 * int(row["P_60YMAS"]) / tot, 1),
                      "fuente": "INEGI, Censo de Población y Vivienda 2020 (ITER)"})
    escribir("poblacion_municipios.csv", filas)
    return filas


def instituciones_denue():
    z = zipfile.ZipFile(FUENTES / "denue_14_csv.zip")
    nombre = next(n for n in z.namelist() if n.startswith("conjunto_de_datos") and n.endswith(".csv"))
    r = csv.DictReader(io.TextIOWrapper(z.open(nombre), encoding="latin-1"))
    filas = []
    for row in r:
        tipo = SCIAN.get(row["CODIGO_ACT"])
        if not tipo or row["MUNICIPIO"] not in MUNICIPIOS_PILOTO:
            continue
        filas.append({
            "denue_id": row["ID"], "nombre": row["NOM_ESTAB"].strip().title(), "tipo": tipo,
            "codigo_scian": row["CODIGO_ACT"], "actividad": row["NOMBRE_ACT"].strip(),
            "sector": "público" if row["CODIGO_ACT"].endswith("2") else "privado",
            "personal_ocupado": row["PER_OCU"], "municipio": row["MUNICIPIO"], "cve_mun": row["CVE_MUN"],
            "latitud": row["LATITUD"], "longitud": row["LONGITUD"],
            "fuente": "INEGI, DENUE Jalisco",
        })
    filas.sort(key=lambda f: (f["municipio"], f["tipo"], f["nombre"]))
    escribir("instituciones_denue.csv", filas)
    return filas


def main():
    faltan = [f for f in ("pm_ef_2024.xlsx", "iter_14_cpv2020_csv.zip", "denue_14_csv.zip") if not (FUENTES / f).exists()]
    if faltan:
        sys.exit(f"Faltan archivos en {FUENTES}: {faltan}. Ver las URLs al inicio de este script.")
    print("Procesando fuentes de INEGI...")
    carencia_por_entidad()
    poblacion_municipios()
    instituciones_denue()


if __name__ == "__main__":
    main()
