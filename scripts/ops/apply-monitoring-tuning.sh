#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
KUBE_PROM_VALUES="${KUBE_PROM_VALUES:-${ROOT_DIR}/ops/k8s/monitoring/kube-prometheus-stack-values.yaml}"
LOKI_VALUES="${LOKI_VALUES:-${ROOT_DIR}/ops/k8s/monitoring/loki-values.yaml}"

MONITORING_NAMESPACE="${MONITORING_NAMESPACE:-monitoring}"
LOGGING_NAMESPACE="${LOGGING_NAMESPACE:-logging}"
KUBE_PROM_RELEASE="${KUBE_PROM_RELEASE:-kube-prom}"
LOKI_RELEASE="${LOKI_RELEASE:-loki}"
KUBE_PROM_CHART="${KUBE_PROM_CHART:-prometheus-community/kube-prometheus-stack}"
LOKI_CHART="${LOKI_CHART:-grafana/loki}"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl is required." >&2
  exit 1
fi
if ! command -v helm >/dev/null 2>&1; then
  echo "helm is required." >&2
  exit 1
fi

if [[ ! -f "${KUBE_PROM_VALUES}" ]]; then
  echo "Missing values file: ${KUBE_PROM_VALUES}" >&2
  exit 1
fi
if [[ ! -f "${LOKI_VALUES}" ]]; then
  echo "Missing values file: ${LOKI_VALUES}" >&2
  exit 1
fi

echo "[monitoring] validating cluster access"
kubectl cluster-info >/dev/null

echo "[monitoring] refreshing helm repos"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo add grafana https://grafana.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update >/dev/null

echo "[monitoring] applying ${KUBE_PROM_RELEASE} (${KUBE_PROM_CHART})"
helm upgrade --install "${KUBE_PROM_RELEASE}" "${KUBE_PROM_CHART}" \
  --namespace "${MONITORING_NAMESPACE}" \
  --reuse-values \
  -f "${KUBE_PROM_VALUES}"

echo "[monitoring] applying ${LOKI_RELEASE} (${LOKI_CHART})"
helm upgrade --install "${LOKI_RELEASE}" "${LOKI_CHART}" \
  --namespace "${LOGGING_NAMESPACE}" \
  --reuse-values \
  -f "${LOKI_VALUES}"

echo "[monitoring] done"
