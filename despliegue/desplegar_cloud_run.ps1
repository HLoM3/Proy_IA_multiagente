<#
Despliega el sistema en Cloud Run con URL pública (interfaz de adk web).

Requisitos:
  - gcloud CLI instalado y sesión iniciada por la persona dueña del proyecto (gcloud auth login).
  - En .env, GOOGLE_API_KEY_DESPLIEGUE: una llave de Gemini SÓLO para el despliegue, con límite de gasto en
    AI Studio. Como la URL es pública, quien la tenga gasta de esa llave.

Uso (desde banco_alimentos):
  .\despliegue\desplegar_cloud_run.ps1 -ProjectId mi-proyecto

La llave se guarda en Secret Manager: no se imprime ni entra a la imagen.
Para apagarlo: gcloud run services delete banco-alimentos --region us-central1
#>
param(
    [Parameter(Mandatory)] [string] $ProjectId,
    [string] $Region = "us-central1",
    [string] $Servicio = "banco-alimentos",
    [string] $Secreto = "gemini-api-key-despliegue"
)
# gcloud escribe avisos normales en stderr; en PowerShell 5.1 "Stop" los volvería errores.
# Cada paso revisa su código de salida con Revisar.
$ErrorActionPreference = "Continue"
function Paso($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Revisar { if ($LASTEXITCODE -ne 0) { throw "Falló el paso anterior (código $LASTEXITCODE)" } }

$linea = Get-Content .env | Where-Object { $_ -match '^GOOGLE_API_KEY_DESPLIEGUE=.+' } | Select-Object -First 1
if (-not $linea) { throw "Falta GOOGLE_API_KEY_DESPLIEGUE en .env (una llave dedicada con límite de gasto)." }
$llave = $linea.Substring("GOOGLE_API_KEY_DESPLIEGUE=".Length).Trim()

Paso "Proyecto $ProjectId"
gcloud config set project $ProjectId; Revisar
$numero = (gcloud projects describe $ProjectId --format "value(projectNumber)"); Revisar

Paso "Activando APIs (Run, Cloud Build, Artifact Registry, Secret Manager)"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com `
    secretmanager.googleapis.com; Revisar

Paso "Llave de Gemini en Secret Manager ($Secreto)"
$tmp = New-TemporaryFile
try {
    [IO.File]::WriteAllText($tmp, $llave)
    gcloud secrets describe $Secreto 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { gcloud secrets versions add $Secreto --data-file $tmp }
    else { gcloud secrets create $Secreto --replication-policy automatic --data-file $tmp }
    Revisar
} finally { Remove-Item $tmp -Force }
gcloud secrets add-iam-policy-binding $Secreto --member "serviceAccount:$numero-compute@developer.gserviceaccount.com" `
    --role roles/secretmanager.secretAccessor | Out-Null; Revisar

Paso "Construyendo y desplegando $Servicio (URL pública, una sola instancia)"
# Cuenta de servicio sólo para construir (roles/run.builder + roles/serviceusage.serviceUsageConsumer):
# la cuenta por defecto que ejecuta el contenedor no recibe permisos extra.
$cuentaBuild = "banco-build@$ProjectId.iam.gserviceaccount.com"
gcloud iam service-accounts describe $cuentaBuild 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    gcloud iam service-accounts create banco-build --display-name "Build de banco-alimentos (Cloud Run)"; Revisar
    foreach ($rol in "roles/run.builder", "roles/serviceusage.serviceUsageConsumer") {
        gcloud projects add-iam-policy-binding $ProjectId --member "serviceAccount:$cuentaBuild" --role $rol `
            --condition None | Out-Null; Revisar
    }
}
gcloud run deploy $Servicio --source . --region $Region --allow-unauthenticated `
    --build-service-account "projects/$ProjectId/serviceAccounts/$cuentaBuild" `
    --max-instances 1 --concurrency 10 --memory 1Gi --cpu 1 --timeout 600 `
    --set-secrets "GOOGLE_API_KEY=${Secreto}:latest" `
    --set-env-vars "MODELO_GEMINI=gemini-3.5-flash,GOOGLE_GENAI_USE_ENTERPRISE=0"; Revisar

$url = gcloud run services describe $Servicio --region $Region --format "value(status.url)"
Paso "Listo: $url"
