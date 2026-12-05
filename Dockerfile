# Imagen para Cloud Run: sirve la interfaz de adk web con el sistema completo
# (coordinador, 4 agentes y el servidor MCP del almacén, que corre como subproceso stdio).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONWARNINGS=ignore \
    PORT=8080

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Usuario sin privilegios; necesita escribir en datos/ y salidas/ (el almacén simulado vive en el contenedor).
RUN useradd --create-home banco && mkdir -p salidas && chown -R banco:banco /app
USER banco

# La llave de Gemini llega como variable de entorno desde Secret Manager (GOOGLE_API_KEY), nunca en la imagen.
CMD ["sh", "-c", "adk web --host 0.0.0.0 --port ${PORT} --no-reload ."]
