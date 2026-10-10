"""Render the production Kubernetes resource list as JSON (valid YAML)."""

from __future__ import annotations

import json
import os


NAMESPACE = os.getenv("IALP_K8S_NAMESPACE", "ialp")
REGISTRY = os.getenv("IALP_IMAGE_REGISTRY", "ghcr.io/replace-me/ialp")
SERVICES = {
    "quiz": ("quiz-generator:latest", "ai_services.quiz_generator:app", "QUIZ_SERVICE_URL"),
    "grading": ("automated-grader:latest", "ai_services.automated_grader:app", "GRADING_SERVICE_URL"),
    "summary": ("slide-summarizer:latest", "ai_services.slide_summarizer:app", "SUMMARY_SERVICE_URL"),
    "dropout": ("dropout-predictor:latest", "ai_services.dropout_predictor:app", "DROPOUT_SERVICE_URL"),
    "originality": ("originality-checker:latest", "ai_services.originality_checker:app", "PLAGIARISM_SERVICE_URL"),
    "path": ("path-recommender:latest", "ai_services.path_recommender:app", "PATH_SERVICE_URL"),
    "tutor": ("socratic-tutor:latest", "ai_services.tutoring_chatbot:app", "CHATBOT_SERVICE_URL"),
    "difficulty": ("adaptive-difficulty:latest", "ai_services.adaptive_difficulty:app", "DIFFICULTY_SERVICE_URL"),
    "engagement": ("engagement-detector:latest", "ai_services.engagement_detector:app", "ENGAGEMENT_SERVICE_URL"),
    "knowledge": ("knowledge-service:latest", "ai_services.knowledge_service:app", "KNOWLEDGE_SERVICE_URL"),
}


def metadata(name: str, **extra) -> dict:
    return {"name": name, "namespace": NAMESPACE, "labels": {"app.kubernetes.io/name": name, "app.kubernetes.io/part-of": "ialp"}, **extra}


def service_resources(name: str, image: str, module: str) -> list[dict]:
    labels = {"app": f"ialp-{name}"}
    container = {
        "name": name, "image": f"{REGISTRY}/{image}", "imagePullPolicy": "IfNotPresent",
        "command": ["uvicorn", module, "--host", "0.0.0.0", "--port", "8000"],
        "ports": [{"name": "http", "containerPort": 8000}],
        "readinessProbe": {"httpGet": {"path": "/health", "port": "http"}, "periodSeconds": 10, "failureThreshold": 6},
        "livenessProbe": {"httpGet": {"path": "/health", "port": "http"}, "initialDelaySeconds": 20, "periodSeconds": 20},
        "resources": {"requests": {"cpu": "100m", "memory": "256Mi"}, "limits": {"cpu": "2", "memory": "4Gi"}},
        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": False, "capabilities": {"drop": ["ALL"]}},
    }
    deployment = {
        "apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata(f"ialp-{name}"),
        "spec": {"replicas": 1, "strategy": {"type": "RollingUpdate"}, "selector": {"matchLabels": labels},
                 "template": {"metadata": {"labels": labels, "annotations": {"prometheus.io/scrape": "true", "prometheus.io/port": "8000"}},
                              "spec": {"containers": [container]}}},
    }
    service = {"apiVersion": "v1", "kind": "Service", "metadata": metadata(f"ialp-{name}"), "spec": {"selector": labels, "ports": [{"name": "http", "port": 8000, "targetPort": "http"}]}}
    return [deployment, service]


def main() -> None:
    items: list[dict] = [{"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NAMESPACE}}]
    urls = [{"name": env, "value": f"http://ialp-{name}:8000"} for name, (_image, _module, env) in SERVICES.items()]
    api_labels = {"app": "ialp-api"}
    items.extend([
        {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata("ialp-api"), "spec": {
            "replicas": 2, "strategy": {"type": "RollingUpdate"}, "selector": {"matchLabels": api_labels},
            "template": {"metadata": {"labels": api_labels, "annotations": {"prometheus.io/scrape": "true", "prometheus.io/port": "8000"}}, "spec": {"containers": [{
                "name": "api", "image": f"{REGISTRY}/api:latest", "ports": [{"name": "http", "containerPort": 8000}],
                "env": [{"name": "IALP_MODEL_MODE", "value": "service"}, {"name": "IALP_REDIS_URL", "value": "redis://ialp-redis:6379/0"}, *urls,
                        {"name": "IALP_DATABASE_URL", "valueFrom": {"secretKeyRef": {"name": "ialp-secrets", "key": "database-url"}}}],
                "readinessProbe": {"httpGet": {"path": "/api/health", "port": "http"}}, "livenessProbe": {"httpGet": {"path": "/api/health", "port": "http"}, "initialDelaySeconds": 20},
                "resources": {"requests": {"cpu": "250m", "memory": "256Mi"}, "limits": {"cpu": "2", "memory": "1Gi"}},
                "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
            }]}}}},
        {"apiVersion": "v1", "kind": "Service", "metadata": metadata("ialp-api"), "spec": {"selector": api_labels, "ports": [{"name": "http", "port": 80, "targetPort": "http"}]}},
        {"apiVersion": "autoscaling/v2", "kind": "HorizontalPodAutoscaler", "metadata": metadata("ialp-api"), "spec": {"scaleTargetRef": {"apiVersion": "apps/v1", "kind": "Deployment", "name": "ialp-api"}, "minReplicas": 2, "maxReplicas": 8, "metrics": [{"type": "Resource", "resource": {"name": "cpu", "target": {"type": "Utilization", "averageUtilization": 65}}}]}},
        {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata("ialp-redis"), "spec": {"replicas": 1, "selector": {"matchLabels": {"app": "ialp-redis"}}, "template": {"metadata": {"labels": {"app": "ialp-redis"}}, "spec": {"containers": [{"name": "redis", "image": "redis:7-alpine", "args": ["--appendonly", "yes"], "ports": [{"containerPort": 6379}], "resources": {"requests": {"cpu": "50m", "memory": "64Mi"}, "limits": {"cpu": "500m", "memory": "512Mi"}}}]}}}},
        {"apiVersion": "v1", "kind": "Service", "metadata": metadata("ialp-redis"), "spec": {"selector": {"app": "ialp-redis"}, "ports": [{"port": 6379}]}},
    ])
    for name, (image, module, _env) in SERVICES.items():
        items.extend(service_resources(name, image, module))
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": items}, indent=2))


if __name__ == "__main__":
    main()
