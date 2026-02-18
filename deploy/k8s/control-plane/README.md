# Control Plane Kubernetes Baseline

These manifests provide a minimal baseline to run the standalone control-plane app.

## Apply

```bash
kubectl apply -f deploy/k8s/control-plane/
```

## Required secret values

- `CONTROL_ADMIN_KEY`
- `DATABASE_URL` (reserved for future persistent backend wiring)

## Endpoints

- Liveness: `/healthz`
- Readiness: `/readyz`
