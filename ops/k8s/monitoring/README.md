# Monitoring Footprint Tuning

These files keep monitoring memory limits under source control for small Baseliner worker nodes.

The launch profile also raises Prometheus/Loki retention to 14 days and adds Baseliner-specific alert rules for API 5xx bursts and worker backlog aging.

## Files

- `kube-prometheus-stack-values.yaml`
- `loki-values.yaml`

## Apply from control-plane host

Run:

```bash
scripts/ops/apply-monitoring-tuning.sh
```

Requirements:

- cluster-admin equivalent Kubernetes permissions
- `helm` and `kubectl` installed on the control-plane host

Optional overrides:

```bash
MONITORING_NAMESPACE=monitoring \
LOGGING_NAMESPACE=logging \
KUBE_PROM_RELEASE=kube-prom \
LOKI_RELEASE=loki \
scripts/ops/apply-monitoring-tuning.sh
```

## Verify

```bash
kubectl -n monitoring get statefulset prometheus-kube-prom-kube-prometheus-prometheus -o yaml | rg -n "retention|resources"
kubectl -n monitoring get deploy kube-prom-grafana -o yaml | rg -n "resources"
kubectl -n logging get statefulset loki -o yaml | rg -n "retention|resources"
```
