FROM python:3.13-slim
WORKDIR /app
COPY requirements-ai.txt .
RUN pip install --no-cache-dir -r requirements-ai.txt
COPY ai_services ./ai_services
EXPOSE 8000
