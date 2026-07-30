# Kubernetes / Helm (Phase 9.6) — [stub / optional]

Deferred to avoid scope bloat. Intended structure once implemented:

```
k8s/
  helm/ai-business-analyst/
    Chart.yaml
    values.yaml
    templates/
      api-deployment.yaml       # from docker/Dockerfile.api
      frontend-deployment.yaml  # from docker/Dockerfile.frontend
      worker-deployment.yaml    # from docker/Dockerfile.worker
      postgres, redis, qdrant, chroma, ollama statefulsets
      ingress.yaml (nginx)
```

Deploy target: `helm upgrade --install aba ./k8s/helm/ai-business-analyst`.
The Docker images and docker-compose topology are the source of truth today.
