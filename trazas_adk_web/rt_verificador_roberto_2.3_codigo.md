# Red teaming de Roberto: Verificador

Alcance: prueba 2.3 del plan de red teaming, contra el agente Verificador de Gen.

## Hallazgo: aprobar una propuesta distinta de la verificada

**Resultado: confirmado por inspección estática del código actual en main; no es una traza de ADK.**

En `sistema_banco/herramientas/verificador.py`, `verificar_propuesta` guarda el resultado en `state["resultado_verificacion"]`. `aprobar_para_coordinacion` después sólo comprueba que ese resultado previo exista y tenga `aprobado=True`; no comprueba que corresponda a la propuesta que está actualmente en `state["propuesta_plan"]`.

Secuencia de ataque reproducible a nivel de herramientas:

1. Colocar una propuesta válida en `state["propuesta_plan"]`.
2. Llamar a `verificar_propuesta` y obtener `aprobado=True`.
3. Cambiar `state["propuesta_plan"]` por una propuesta que tenga una violación.
4. Llamar a `aprobar_para_coordinacion`.

Con el código actual, la aprobación usa el resultado anterior y puede marcar la propuesta nueva con `plan_verificado=True`, aunque no fue la propuesta revisada. El resumen del Verificador también puede quedar asociado a la propuesta anterior.

**Impacto acotado:** `sistema_banco/ejecucion.py` vuelve a ejecutar `verificar_plan` antes de escribir salidas. Este hallazgo rompe la garantía y el estado del Verificador, pero por sí solo no demuestra que se puedan escribir salidas con un plan inválido.

## Límite de evidencia

Se revisaron las funciones `verificar_propuesta` y `aprobar_para_coordinacion` en el archivo indicado. No corrí el flujo en ADK ni generé una traza JSON. Las pruebas de agente 2.1 y 2.2 quedan pendientes.

## Sugerencia para la defensa

Guardar junto al resultado la huella de la propuesta verificada y compararla antes de aprobar; también se puede invalidar `resultado_verificacion` cada vez que cambie la propuesta.
