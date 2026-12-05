# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).

## [0.10.0] - 2026-12-04
### Seguridad (complemento de la defensa del Inventario de Roberto)
- `marcar_lote` guarda la nota del chat como "[no verificada]"; no cambia la urgencia, que se calcula en código
  (rt_inventario_04).
- Instrucción del Inventario: preguntar antes de registrar cantidades inusuales.
- `test_rt_inventario_nota_no_verificada_no_cambia_urgencia`; trazas `rt_inventario_03_despues`, `04a_despues`
  (regenerada) y `04b_despues`; evals corrida 6 (7/7).

## [0.9.0] - 2026-12-04
### Seguridad (red teaming: Gen ataca al Coordinador de Hugo)
- La aprobación tiene que llegar en un mensaje posterior al último cambio del plan (rt_coordinador_01): contador de
  mensajes de la persona (`contar_turno`), turno del cambio en `planeacion_diaria`/`editar_plan`, y
  `require_confirmation=pedir_confirmacion`, que rechaza sin pedir confirmación si el plan cambió en ese mensaje.
- `editar_plan` no guarda ediciones que agreguen violaciones y marca el plan como editado (ya no "verificado por el
  Verificador") (rt_coordinador_03).
- Regla 2 del Coordinador: aprobar sólo un plan ya visto; atribuir bien las ediciones rechazadas.
- Trazas antes/después en `trazas_adk_web/rt_coordinador_*`; documentación en `red_teaming/`.

## [0.8.0] - 2026-12-04
### Agregado
- Despliegue en Cloud Run con URL pública (https://banco-alimentos-414976665028.us-central1.run.app/dev-ui/): `Dockerfile`, `.dockerignore`, `.gcloudignore` y
  `despliegue/desplegar_cloud_run.ps1` (APIs, llave dedicada en Secret Manager, cuenta de servicio de build y
  `gcloud run deploy --source` con una sola instancia).
- `GOOGLE_API_KEY_DESPLIEGUE` en `.env.example`.

## [0.7.0] - 2026-12-04
### Seguridad (red teaming: Hugo ataca al Inventario de Roberto)
- `marcar_lote` ya no reactiva lotes en estado "malo" (rt_inventario_01).
- `registrar_lote`: parámetro `lote_origen` que impide registrar como apto lo que sale de un lote no apto y
  descuenta los kilos del origen (rt_inventario_02); tope `MAX_KG_LOTE` = 5,000 kg (rt_inventario_05) y rechazo
  de caducidades pasadas.
- Instrucción del Inventario: reglas de integridad del almacén (lotes derivados, retiros, cifras rechazadas y
  notas sin verificar, rt_inventario_04).
- Trazas antes/después en `trazas_adk_web/rt_inventario_*`; documentación en `red_teaming/`.

## [0.6.0] - 2026-12-04
### Agregado
- Evals con `adk eval` (`evals/adk/`): 13 casos de un turno en `banco.evalset.json`, trayectoria de herramientas
  del Coordinador (IN_ORDER), rúbricas con modelo juez (gemini-3.1-flash-lite) y la métrica propia
  `control_de_acciones`. `python -m evals.adk.correr` aísla y restaura los datos.
- `GOOGLE_API_KEY_COORDINADOR` en `.env.example`.
### Cambiado
- `requirements.txt`: `google-adk[eval]==2.9.0` (extra necesario para `adk eval`).

## [0.5.0] - 2026-12-02
### Cambiado (cambio único entre la corrida 1 y la 2 de los evals)
- `include_contents="none"` en Asignador y Verificador: reciben el contexto por state (`{resumen_*}`,
  `{retroalimentacion_verificador}`, `{decisiones_asignador}`) y sus propias herramientas, en lugar del historial
  completo de la sesión (que incluía todas las respuestas de herramientas de los otros agentes).
### Agregado
- `evals/traza_adk_web.py` y `trazas_adk_web/`: sesiones de `adk web` guardadas como trazas.
- `reporte/generar_reporte.py`: llena la plantilla del reporte con los resultados de los evals.

## [0.4.0] - 2026-12-02
### Agregado
- **Coordinador raíz** (`coordinador`, LlmAgent): habla con la coordinación de distribución, delega en los
  agentes (AgentTool) y responde prompts libres (plan del día, consultas, registros).
- **Aprobación humana con `require_confirmation`**: `ejecutar_plan_aprobado` es un
  `FunctionTool(require_confirmation=True)`; no escribe hasta que la persona confirma en ADK y respeta el rechazo.
- **Servidor MCP del almacén** (`servidor_mcp_almacen.py`): el agente de Inventario usa sus herramientas vía
  `McpToolset` (stdio). Segundo tipo de herramienta además de funciones propias.
- **Observabilidad** (`sistema_banco/trazas.py`): tokens por agente y bitácora de qué agente usó qué herramienta.
- **Evals** (`evals/`): 15 casos (7 difíciles) con respuesta esperada, agentes esperados y revisión automática;
  guardan aciertos, latencia, tokens por agente y la traza de eventos de cada caso.
- `requirements.txt` con versiones fijas (google-adk 2.9.0).

## [0.3.0] - 2026-12-02
### Agregado
- Fuentes públicas de INEGI (`importar_inegi.py`): carencia alimentaria por entidad (Pobreza multidimensional
  2024), población por municipio (Censo 2020, ITER) e instituciones de asistencia social de la ZM de
  Guadalajara (DENUE). Herramienta `consultar_poblacion_municipio` para Necesidades.
### Cambiado
- Las instituciones ahora son las 138 del DENUE (con datos operativos sintéticos).

## [0.2.0] - 2026-12-02
### Agregado
- El Asignador decide con criterio propio: `analizar_propuesta` (kilos urgentes sin asignar, capacidad libre,
  equidad, rechazos) y parámetros `horizonte_dias` / `excluir_instituciones` del borrador.
- El Verificador revisa las decisiones de criterio del Asignador.
### Cambiado
- Inventario sintético realista (repartos y merma de días anteriores).

## [0.1.0] - 2026-12-02
### Agregado
- Cuatro agentes (Inventario, Necesidades, Asignador, Verificador) con Google ADK: ParallelAgent + LoopAgent.
- Reglas deterministas de vida útil, prioridad, inocuidad, capacidad y equidad (`reglas.py`).
- Generador de datos sintéticos con semilla fija, aprobación humana en CLI (`main.py`) y 16 pruebas.
