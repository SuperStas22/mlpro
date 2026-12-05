#!/usr/bin/env bash
# Поднимает платформу проекта одной командой: kind, MLflow, RustFS/S3, Airflow,
# Traefik, metrics-server, Prometheus и Grafana.
# Повторный запуск безопасен: существующие ресурсы обновляются на месте.
set -euo pipefail

CLUSTER=${CLUSTER:-logp}
S3_KEY=${S3_KEY:-dvcadmin}
S3_SECRET=${S3_SECRET:-dvc-secret-123}
cd "$(dirname "$0")/.."

# Лучше остановиться с понятной ошибкой до частично созданного кластера.
for tool in curl docker helm kind kubectl; do
  command -v "$tool" >/dev/null || {
    echo "Ошибка: не найдена обязательная команда '$tool'" >&2
    exit 1
  }
done

echo "== kind cluster: $CLUSTER"
if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER" --config platform/kind-config.yaml
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null

echo "== Загружаем уже скачанные platform-образы в kind"
# Архив одной архитектуры работает и с containerd image store Docker Desktop.
ARCH=$(docker version --format '{{.Server.Arch}}')
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
for IMAGE in apache/airflow:3.3.2 ghcr.io/mlflow/mlflow:v3.16.1 rustfs/rustfs:1.0.0; do
  if docker image inspect "$IMAGE" >/dev/null 2>&1; then
    docker save --platform "linux/$ARCH" "$IMAGE" -o "$TMP/image.tar"
    kind load image-archive "$TMP/image.tar" --name "$CLUSTER" >/dev/null
    echo "  $IMAGE"
  fi
done

echo "== MLflow, RustFS/S3 и Airflow"
kubectl apply -f platform/mlflow.yaml
kubectl -n mlops create secret generic s3-credentials \
  --from-literal=AWS_ACCESS_KEY_ID="$S3_KEY" \
  --from-literal=AWS_SECRET_ACCESS_KEY="$S3_SECRET" \
  --dry-run=client -o yaml | kubectl apply -f -
# ConfigMap должна существовать до старта Airflow. Если optional-том был
# смонтирован при её отсутствии, kubelet оставит каталог DAG пустым.
kubectl -n mlops create configmap airflow-dags \
  --from-literal=placeholder.txt="DAG загружает CI" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f platform/s3.yaml -f platform/airflow.yaml

echo "== Traefik, metrics-server, Prometheus и Grafana"
helm repo add traefik https://traefik.github.io/charts >/dev/null 2>&1 || true
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/ >/dev/null 2>&1 || true
helm upgrade --install traefik traefik/traefik --version 41.6.0 \
  --namespace traefik --create-namespace \
  --values platform/traefik-values.yaml --wait
helm upgrade --install metrics-server metrics-server/metrics-server --version 3.14.0 \
  --namespace kube-system --values platform/metrics-server-values.yaml --wait
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack --version 91.5.2 \
  --namespace monitoring --create-namespace \
  --values platform/monitoring-values.yaml

echo "== Ingress routes"
kubectl apply -f platform/ingress.yaml

echo "== Ждём platform-поды"
kubectl -n mlops rollout status deployment/mlflow deployment/rustfs deployment/airflow --timeout=15m
kubectl -n monitoring rollout status deployment/monitoring-grafana --timeout=15m

echo "== Создаём бакет dvc"
BUCKET_READY=0
for ATTEMPT in $(seq 1 30); do
  CODE=$(curl -s -o /dev/null -w '%{http_code}' -X PUT \
    --aws-sigv4 "aws:amz:us-east-1:s3" \
    --user "$S3_KEY:$S3_SECRET" http://s3.localhost/dvc) || CODE=000
  if [ "$CODE" = 200 ] || [ "$CODE" = 409 ]; then
    echo "Бакет dvc готов (HTTP $CODE)"
    BUCKET_READY=1
    break
  fi
  sleep 2
done
test "$BUCKET_READY" -eq 1

echo "== Waiting for resource metrics"
for attempt in $(seq 1 30); do
  kubectl top nodes >/dev/null 2>&1 && break
  if [ "$attempt" -eq 30 ]; then
    echo "Ошибка: metrics-server не отдал метрики за 150 секунд" >&2
    exit 1
  fi
  sleep 5
done

echo
echo "MLflow:    http://mlflow.localhost"
echo "Airflow:   http://airflow.localhost"
echo "Grafana:   http://grafana.localhost (admin/admin)"
echo "S3 API:    http://s3.localhost"
echo "S3 console:http://s3-console.localhost/rustfs/console/index.html ($S3_KEY / $S3_SECRET)"
echo "Service:   http://logp.localhost (после деплоя)"
