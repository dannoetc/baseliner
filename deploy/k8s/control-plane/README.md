# Control Plane Kubernetes Baseline

These manifests provide a minimal baseline to run the standalone control-plane app.

## Apply

```bash
kubectl apply -f deploy/k8s/control-plane/rbac.yaml
kubectl apply -f deploy/k8s/control-plane/
```

If you deploy outside the `default` namespace, update `subjects[0].namespace` in
`deploy/k8s/control-plane/rbac.yaml` before applying.

## Required secret values

- `CONTROL_ADMIN_KEY`
- `CONTROL_DATABASE_URL`

## Endpoints

- Liveness: `/healthz`
- Readiness: `/readyz`
