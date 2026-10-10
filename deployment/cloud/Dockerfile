FROM python:3.13-slim
WORKDIR /app
COPY requirements-cloud.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt
# Explicit allowlist: never copy data, .env, desktop builds or private credentials.
COPY app ./app
COPY ai_services ./ai_services
COPY scripts/cloud_backend.py ./scripts/cloud_backend.py
RUN mkdir -p /app/cache/uploads && chown -R 65532:65532 /app/cache
ENV PYTHONPATH=/app IALP_CLOUD_MODE=1 IALP_PUBLIC_MODE=1 IALP_LLM_PROVIDER=gemini IALP_STORAGE_PROVIDER=supabase IALP_DATABASE_SCHEMA=ialp IALP_MODEL_MODE=service IALP_STORAGE_DIR=/app/cache/uploads
USER 65532:65532
EXPOSE 8000
CMD ["python", "scripts/cloud_backend.py"]
