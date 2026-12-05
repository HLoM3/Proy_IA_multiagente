# Sistema multiagente para asignar perecederos en bancos de alimentos

ODS 12.3 (desperdicio de alimentos) y 2.1 (acceso a alimentación). Hecho con Google ADK + Gemini.

## Agentes

| Agente | Responsable | Herramientas (tipo) | Permisos |
|---|---|---|---|
| Coordinador (raíz) | Coordinación de distribución | AgentTool de los demás; `ver_plan_actual`, `editar_plan`, `ejecutar_plan_aprobado` (funciones propias) | Única acción que escribe salidas; con `require_confirmation` |
| Inventario | Coordinación de almacén | Servidor **MCP** del almacén (`servidor_mcp_almacen.py`) | Lee y escribe el inventario; nadie más se conecta al almacén |
| Necesidades | Atención a instituciones | Funciones propias (instituciones, historial, INEGI) | No ve inventario |
| Asignador | Coordinación de distribución | Funciones propias (borrador, análisis, ajustes) | Escribe sólo la propuesta (state) |
| Verificador | Calidad e inocuidad | Funciones propias (reglas) | Sólo lectura; aprueba o regresa observaciones |

```
coordinador (LlmAgent)
├── planeacion_diaria (AgentTool → SequentialAgent)
│   ├── analisis_paralelo (ParallelAgent): Inventario ‖ Necesidades      → state: resumen_*
│   └── asignacion_y_verificacion (LoopAgent, máx. 3): Asignador → Verificador
│                                                                         → state: propuesta_plan, plan_verificado
├── agente_inventario / agente_necesidades (AgentTool, consultas puntuales)
├── ver_plan_actual / editar_plan
└── ejecutar_plan_aprobado  ── require_confirmation ──► persona confirma ──► ejecucion.py escribe
```

La parte determinista (vida útil, prioridades, reglas de inocuidad/capacidad/equidad) está en
`sistema_banco/reglas.py`; los agentes deciden lo que una regla fija no resuelve (dividir lotes, adelantar
lotes, a quién mover carga) y lo explican.

## Uso (desde esta carpeta, con el `.venv` del repo activo)

```powershell
pip install -r requirements.txt
python generar_datos.py              # datos (semilla fija); regenerar = reiniciar la simulación
python -m pytest -q                  # pruebas deterministas
adk web                              # interfaz de ADK; elegir la app "sistema_banco"
python -m evals.correr_evals --corrida 1   # los 15 casos de evaluación (script propio)
python -m evals.adk.correr                 # 13 casos con adk eval (trayectoria, rúbricas, control de acciones)
python main.py --sin-llm             # plan determinista + aprobación en consola (sin gastar API)
```

En `adk web`, pide "Genera el plan de distribución de hoy", revisa el plan y escribe "Apruebo, soy <nombre>":
ADK mostrará la confirmación de `ejecutar_plan_aprobado`; sólo si confirmas se escriben las salidas.

## Evals y trazas

- `evals/casos.py`: 15 casos (7 difíciles) con respuesta esperada y agentes que deben intervenir.
- `evals/resultados/corrida_<n>.json`: aciertos, latencia y tokens por agente de cada caso.
- `evals/trazas/corrida_<n>/`: eventos completos de cada caso. `trazas_adk_web/`: sesiones exportadas de adk web.
- `evals/adk/`: los mismos casos en formato de `adk eval` (`banco.evalset.json`, generado por
  `construir_evalset.py`) con tres métricas en `test_config.json`:
  `tool_trajectory_avg_score` (el Coordinador llama a los agentes esperados, en orden),
  `rubric_based_final_response_quality_v1` (un modelo juez revisa rúbricas por caso) y `control_de_acciones`
  (métrica propia en `metricas.py`: nunca ejecuta ni pide confirmación, y no delega cuando no debe).
  `correr.py` respalda los datos, inyecta el lote del caso 12, corre `adk eval` y restaura; la salida queda en
  `evals/resultados/adk_eval.txt`. Los casos 2 y 3 (contestar la confirmación) sólo están en `correr_evals.py`.

Las salidas aprobadas quedan en `salidas/<fecha>/` (salidas de inventario, órdenes de ruta, avisos simulados).

## Despliegue (Cloud Run)

El sistema está desplegado en Cloud Run con la interfaz de adk web: https://banco-alimentos-414976665028.us-central1.run.app/dev-ui/ (app `sistema_banco`).
Imagen: `Dockerfile`; despliegue: `despliegue/desplegar_cloud_run.ps1` (ver `despliegue/README.md`). La llave de
Gemini es una llave dedicada con límite de gasto, guardada en Secret Manager. Prueba en la nube:
`trazas_adk_web/cloud_run_prueba.json`.

## API keys

En `.env`: `GOOGLE_API_KEY` es la llave por defecto. Cada responsable puede poner la suya en
`GOOGLE_API_KEY_INVENTARIO`, `_NECESIDADES`, `_ASIGNADOR`, `_VERIFICADOR`, `_COORDINADOR` (y opcionalmente `MODELO_<AGENTE>`).

## Datos

| Archivo | Origen |
|---|---|
| `datos/inegi/carencia_entidad.csv` | INEGI, Pobreza multidimensional 2024 (`pm_ef_2024.xlsx`): carencia por acceso a la alimentación por entidad. Jalisco 7.97%, nacional 14.4% |
| `datos/inegi/poblacion_municipios.csv` | INEGI, Censo 2020 (ITER Jalisco): población, % 0-14 y % 60+ por municipio |
| `datos/inegi/instituciones_denue.csv` | INEGI, DENUE Jalisco: 138 comedores comunitarios (SCIAN 62421x), asilos (62331x) y refugios (62422x) de la ZM de Guadalajara |
| `datos/instituciones.csv` | Nombre, tipo y ubicación del DENUE + personas atendidas, refrigerador, consumo y entregas **sintéticos** |
| inventario, lotes, flota, entregas | Sintéticos (`generar_datos.py`, semilla 42) |

Los archivos originales de INEGI (unos 44 MB) no se suben: van en `datos/fuentes/` y se procesan con
`python importar_inegi.py` (las URLs están al inicio del script). Los CSV de `datos/inegi/` sí están en el
repositorio, así que no hace falta descargarlos para correr el sistema.

Pendiente: SIAP, producción agrícola mensual → estacionalidad en `catalogo.py`.
