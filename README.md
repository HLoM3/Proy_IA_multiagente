# Sistema multiagente para asignar perecederos en bancos de alimentos

ODS 12.3 (desperdicio de alimentos) y 2.1 (acceso a alimentación). Hecho con Google ADK + Gemini.

## Agentes

| Agente | Responsable | Permisos (herramientas) |
|---|---|---|
| Inventario | Coordinación de almacén | Lee y escribe `inventario.csv` (`marcar_lote`, `registrar_lote`) |
| Necesidades | Atención a instituciones | Lee instituciones, entregas y carencia INEGI; no ve inventario |
| Asignador | Coordinación de distribución | Lee todo; escribe sólo la propuesta (estado de la sesión) |
| Verificador | Calidad e inocuidad | Sólo lectura; aprueba o regresa observaciones |

```
planeacion_diaria (Sequential)
├── analisis_paralelo (Parallel): Inventario ‖ Necesidades
└── asignacion_y_verificacion (Loop, máx. 3): Asignador → Verificador
→ revisión humana (main.py) → ejecucion.py escribe salidas, rutas y avisos
```

La parte determinista (vida útil, prioridades, reglas de inocuidad/capacidad/equidad) está en
`sistema_banco/reglas.py`. Ningún agente tiene herramientas para ejecutar: sólo `main.py`, con el nombre de
quien aprueba, llama a `ejecucion.py`.

## Uso (desde esta carpeta, con el `.venv` del repo activo)

```powershell
pip install -r requirements.txt
python generar_datos.py        # datos sintéticos con semilla fija (regenerar = reiniciar la simulación)
python -m pytest -q            # casos con respuesta conocida
python main.py --sin-llm       # plan determinista + aprobación humana (sin gastar API)
python main.py                 # los 4 agentes + aprobación humana
adk web                        # interfaz de ADK; elegir la app "sistema_banco"
```

Las salidas aprobadas quedan en `salidas/<fecha>/` (salidas de inventario, órdenes de ruta, avisos simulados).

## API keys

En `.env`: `GOOGLE_API_KEY` es la llave por defecto. Cada responsable puede poner la suya en
`GOOGLE_API_KEY_INVENTARIO`, `_NECESIDADES`, `_ASIGNADOR`, `_VERIFICADOR` (y opcionalmente `MODELO_<AGENTE>`).

## Datos

Todo es sintético por ahora (`datos/`). Pendiente reemplazar con fuentes públicas:
- INEGI, Medición de la pobreza 2024: carencia por acceso a la alimentación por entidad → `carencia_entidad.csv`
- INEGI, Censo 2020: población por municipio y edad
- INEGI, DENUE (asistencia social) en la ciudad piloto → `instituciones.csv`
- SIAP, producción agrícola mensual → estacionalidad en `catalogo.py`
