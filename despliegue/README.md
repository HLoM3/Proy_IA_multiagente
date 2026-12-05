# Despliegue en Cloud Run (URL pública)

El sistema corre en Cloud Run con la interfaz de `adk web`. La llave de Gemini vive en Secret Manager.

## Servicio actual

- URL: https://banco-alimentos-414976665028.us-central1.run.app/dev-ui/ (proyecto `gen-lang-client-0715033343`, región `us-central1`).
- Construye con la cuenta de servicio `banco-build` (roles `run.builder` y `serviceusage.serviceUsageConsumer`);
  la cuenta que ejecuta el contenedor no tiene permisos extra.

## Antes de desplegar

1. Crea en AI Studio una llave de Gemini **sólo para el despliegue** y ponle un límite de gasto (p. ej. USD 5).
   Como la URL es pública, quien la tenga puede generar planes con esa llave.
2. Agrégala a `.env` como `GOOGLE_API_KEY_DESPLIEGUE=...` (el `.env` no se sube al repositorio ni a la imagen).

## Desplegar

```powershell
winget install Google.CloudSDK
gcloud auth login
.\despliegue\desplegar_cloud_run.ps1 -ProjectId <proyecto>
```

El script activa las APIs, guarda la llave, construye la imagen en Cloud Build (no hace falta Docker) y despliega.
La primera construcción tarda 5-10 minutos.

## Notas

- `--max-instances 1`: todos ven el mismo almacén. Los CSV viven en el contenedor y vuelven al estado inicial
  cuando el contenedor se reinicia.
- Compartan la URL sólo con quien califica. Costo: Cloud Run escala a cero (centavos); Gemini ~USD 0.50 por plan.
- Para apagarlo después de la calificación: `gcloud run services delete banco-alimentos --region us-central1`.
