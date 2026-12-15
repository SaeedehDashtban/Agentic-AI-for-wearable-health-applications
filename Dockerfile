# Sandbox image: synthetic data generator + mock Technohealth API. No real data, no secrets.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src:/app
WORKDIR /app

COPY requirements-sandbox.txt .
RUN pip install --no-cache-dir -r requirements-sandbox.txt

COPY sandbox/ sandbox/
COPY src/ src/

# Run as a non-root user.
RUN useradd --create-home --uid 1000 sandbox && mkdir -p /data /logs && chown sandbox /data /logs
USER sandbox

EXPOSE 8000
CMD ["uvicorn", "sandbox.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
