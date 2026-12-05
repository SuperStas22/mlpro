# logp-service

Сервис предсказывает липофильность молекулы `logP` по 14 молекулярным дескрипторам. Модель — `HistGradientBoostingRegressor`; данные версионируются DVC, эксперименты и версии модели — MLflow, переобучение запускается Airflow, а сервис и инфраструктура работают в локальном kind-кластере.

Полный разбор ДЗ 3 и ДЗ 4 находится в [`REPORT.md`](REPORT.md). Ноутбук исходного обучения — [`notebooks/train.ipynb`](notebooks/train.ipynb).

## Quickstart ДЗ 4

Нужны Docker, `uv`, `kind`, `kubectl`, Helm и `curl`. Команда `platform/up.sh` идемпотентна: повторный запуск обновляет платформу, не удаляя кластер.

```bash
git clone https://github.com/SuperStas22/mlpro.git
cd mlpro
uv sync --frozen
uv run pytest
bash platform/up.sh
```

Датасет не хранится в Git или Docker-образе. Скрипт восстанавливает закреплённую версию, проверяет MD5 и создаёт файл из DVC-указателя. Учётные данные RustFS записываются только в игнорируемый `.dvc/config.local`:

```bash
uv run dvc remote modify --local laptop access_key_id dvcadmin
uv run dvc remote modify --local laptop secret_access_key dvc-secret-123
bash scripts/bootstrap_data.sh
uv run dvc push -r laptop
```

Первый `champion` создаётся двумя командами. Валидация должна завершиться до обучения:

```bash
MLFLOW_TRACKING_URI=http://mlflow.localhost uv run python -m logp.data
MLFLOW_TRACKING_URI=http://mlflow.localhost uv run python -m logp.train
```

Для CI в GitHub нужно создать secret `DB_PASSWORD`, затем зарегистрировать self-hosted runner в **Settings → Actions → Runners** и добавить ему label `kind`. Runner должен видеть Docker socket и сеть `kind`; токен регистрации берётся только со страницы GitHub и в репозиторий не записывается. После этого workflow `CI` можно запустить вручную или обычным push в `main`.

Проверка платформы:

```bash
curl -s http://logp.localhost/health
curl -s -X POST http://logp.localhost/v1/predict \
  -H 'Content-Type: application/json' -d @good.json
kubectl get pods,ingress -A
```

| Компонент | Адрес | Доступ |
|---|---|---|
| logp-service | <http://logp.localhost> | без авторизации |
| MLflow | <http://mlflow.localhost> | без авторизации |
| Airflow | <http://airflow.localhost> | без авторизации в локальном стенде |
| Grafana | <http://grafana.localhost> | `admin` / `admin` |
| RustFS S3 API | <http://s3.localhost> | локальные DVC credentials |
| RustFS Console | <http://s3-console.localhost/rustfs/console/index.html> | `dvcadmin` / `dvc-secret-123` |

Ручное переобучение запускается в Airflow UI DAG `logp_retrain` либо из терминала:

```bash
kubectl -n mlops exec deployment/airflow -- airflow dags unpause logp_retrain
kubectl -n mlops exec deployment/airflow -- \
  airflow dags trigger logp_retrain --conf '{"max_iter":500}'
```

Если гейт продвинул новую модель в `champion`, задача `rollout` перезапускает `logp-service`. Если улучшения нет, rollout помечается `skipped`, а текущая production-модель продолжает работать.

### Чекпоинты ДЗ 1

- [Результат pytest](docs/screens/tests.png) — все тесты прошли.
- [SELECT из таблицы логов](docs/screens/bad_request.png) — видны запросы со статусами 200 и 422.
- [Две реплики и запрос в kind](docs/screens/req_for_k8s.png) — поды запущены, сервис отвечает.
- [Две реплики в k9s](docs/screens/k9s.png) — обе реплики `logp-service` находятся в рабочем состоянии.

   Нужны `uv`, Docker с compose v2, `kind` и `kubectl`. Порты 8000 и 8080 должны быть свободны.  
   Проверка: три команды  
```  
# 1. Тесты        
    uv sync && uv run pytest        
```  
```  
# 2. Compose: сервис + Postgres, запрос к модели и SELECT из таблицы логов        
    docker compose up -d --build --wait \
  && curl -s -X POST http://127.0.0.1:8000/v1/predict -H 'Content-Type: application/json' -d @good.json && echo \
  && sleep 1 && docker compose exec db psql -U postgres -d logp -c "SELECT request_id, ts, model_version, prediction, latency_ms, status_code FROM predictions ORDER BY ts DESC LIMIT 5"     
```  
```  
# 3. kind: кластер, образ, манифесты, rollout, ответ модели через port-forward        
     kind create cluster --name logp && kubectl config use-context kind-logp \
  && docker build -t logp-service:1.0 . && kind load docker-image logp-service:1.0 --name logp \
  && kubectl apply -f k8s/ && kubectl rollout status deploy/logp-service --timeout=180s \
  && kubectl get deploy,pods -l app=logp \
  && { kubectl port-forward svc/logp-service 8080:80 >/dev/null & PF=$!; sleep 3; \
       curl -s -X POST http://127.0.0.1:8080/v1/predict -H 'Content-Type: application/json' -d @good.json; echo; kill $PF; }     
```  
    3 команду помог доофрмить чатгпт, потому что я мудрил с отступами  и получалось запустить только отдельными командами (в целом работает и без sleep, но я оставил)  
   
   Уборка после проверки: `docker compose down -v && kind delete cluster --name logp`.  
   
   Пример запроса лежит в `good.json`: ибупрофен, экспериментальный logP 3.97.  
```  
{"logp":4.059582599082669,"lipinski_ok":true,"model_version":"hgb-1.0","request_id":"96ad27d2-58cf-4242-8abb-233c7660bd20","latency_ms":7.26}  
```  
**Схема запроса**  
   
   `extra="forbid"`: лишнее поле даёт 422. Границы взяты с запасом относительно обучающих данных.  
  
|  |  |  |  |  
| - | - | - | - |  
|   |    |    |    |  
|   |    |    |    |  
|   |    |    |    |  
| **Поле** |  **Тип** |  **Границы** |  **Смысл** |  
| `MolWt` |  float |  0 < x ≤ 2000 |  молекулярная масса, г/моль |  
| `HeavyAtomCount` |  int |  1..200 |  тяжёлые атомы |  
| `NumHeteroatoms` |  int |  0..200 |  атомы кроме C и H |  
| `fr_halogen` |  int |  0..100 |  атомы галогенов |  
| `NumHDonors`, `NumHAcceptors` |  int |  0..50, 0..100 |  доноры и акцепторы H-связи |  
| `TPSA` |  float |  0..1000 |  топологическая полярная площадь поверхности, Å² |  
| `MolMR` |  float |  0..1000 |  молярная рефракция |  
| `NumRotatableBonds` |  int |  0..200 |  вращающиеся связи |  
| `RingCount`, `NumAromaticRings` |  int |  0..50 |  все циклы и ароматические |  
| `FractionCSP3` |  float |  0..1 |  доля sp3-углерода |  
| `MaxPartialCharge`, `MinPartialCharge` |  float, **опционально** |  −1..1 |  заряды Гастайгера |  

   Кроме границ, схема проверяет согласованность  
    счётчиков: `NumAromaticRings ≤ RingCount`, `fr_halogen ≤ NumHeteroatoms ≤ HeavyAtomCount`, `MinPartialCharge ≤ MaxPartialCharge`  
