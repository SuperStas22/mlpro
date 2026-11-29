## Отчёт по ДЗ 3: DVC, MLflow и Model Registry

### Чекпоинты

| Пункт | Доказательство |
|---|---|
| kind, MLflow и Ingress | [`platform/up.sh`](platform/up.sh), [вывод pods/ingress](#1-локальная-mlops-платформа), [MLflow runs](docs/screens/hw3-mlflow-runs.jpg) |
| DVC v1/v2 | [`data/logP-14000.csv.dvc`](data/logP-14000.csv.dvc), [сырые команды](#2-версионирование-данных-в-dvc), [два `data_md5`](docs/screens/hw3-data-md5-v2.jpg) |
| Общий holdout и MAE-гейт | [`src/logp/train.py`](src/logp/train.py), [`tests/test_train.py`](tests/test_train.py), [`estimate_gate_min_gain.py`](scripts/estimate_gate_min_gain.py) |
| Registry и сервис | [`src/logp/model_store.py`](src/logp/model_store.py), [aliases](docs/screens/hw3-model-registry.jpg), [health](#4-использование-registry-в-сервисе) |
| CI/CD на self-hosted runner | [зелёный run `44936262858`](https://github.com/SuperStas22/mlpro/actions/runs/44936262858), [runner](docs/screens/hw3-runner.png) |
| HPA и нагрузка | [`k8s/hpa.yaml`](k8s/hpa.yaml), [`docs/hpa-results.md`](docs/hpa-results.md), [сырой повтор](#7-hpa-и-нагрузка) |
| Три поломки | [alias](https://github.com/SuperStas22/mlpro/actions/runs/44932311470), [cluster](https://github.com/SuperStas22/mlpro/actions/runs/44932921787), [Ingress](https://github.com/SuperStas22/mlpro/actions/runs/44934594896) |

### 1. Локальная MLOps-платформа

`platform/up.sh` идемпотентно создаёт кластер kind `logp`, устанавливает Traefik и применяет MLflow. Хранилище MLflow вынесено в PVC размером 2 GiB, поэтому эксперименты, Registry и артефакты переживают перезапуск pod. Ingress публикует UI как `http://mlflow.localhost`, а сервис модели как `http://logp.localhost`.

MLflow запущен с отдельным backend store и artifact store на PVC. Доступ из приложения внутри Kubernetes идёт напрямую через Service `http://mlflow.mlops:5000`, без внешнего Ingress.

![Health сервиса и две реплики в kind](docs/screens/hw3-terminal-health.png)

```text
$ kubectl get pods,ingress -A
NAMESPACE      NAME                                      READY  STATUS   RESTARTS
default        pod/logp-service-7497d94494-8v926         1/1    Running  0
default        pod/logp-service-7497d94494-9n26f         1/1    Running  0
default        pod/logp-service-7497d94494-b7tx7         1/1    Running  2 (4d20h ago)
default        pod/logp-service-7497d94494-mtcdt         1/1    Running  0
default        pod/logp-service-7497d94494-psxhn         1/1    Running  0
default        pod/logp-service-7497d94494-scxws         1/1    Running  0
default        pod/postgres-777995c94b-4nc8f             1/1    Running  2 (4d20h ago)
kube-system    pod/coredns-559f6c778d-252c6              1/1    Running  2 (4d20h ago)
kube-system    pod/coredns-559f6c778d-s9r9k              1/1    Running  2 (4d20h ago)
kube-system    pod/etcd-logp-control-plane               1/1    Running  1 (4d20h ago)
kube-system    pod/kindnet-jnpq5                         1/1    Running  2 (4d20h ago)
kube-system    pod/kube-apiserver-logp-control-plane     1/1    Running  1 (4d20h ago)
kube-system    pod/kube-controller-manager-logp-control-plane 1/1 Running 2 (4d20h ago)
kube-system    pod/kube-proxy-mvwrw                      1/1    Running  2 (4d20h ago)
kube-system    pod/kube-scheduler-logp-control-plane     1/1    Running  2 (4d20h ago)
kube-system    pod/metrics-server-995d47bd7-6r8k4        1/1    Running  3 (4d20h ago)
local-path-storage pod/local-path-provisioner-75f7fc7dc5-jkcbc 1/1 Running 3 (4d20h ago)
mlops          pod/mlflow-8577f46949-kfcl8               1/1    Running  2 (4d20h ago)
traefik        pod/traefik-6d9c545874-htjcd              1/1    Running  2 (4d20h ago)

NAMESPACE  NAME                   CLASS    HOSTS               PORTS
default    ingress/logp-service   traefik  logp.localhost      80
mlops      ingress/mlflow         traefik  mlflow.localhost    80
```

### 2. Версионирование данных в DVC

Файл `data/logP-14000.csv` не хранится в Git: Git содержит маленький `.dvc`-указатель, а сами данные находятся в локальном DVC remote `../../dvc-storage`.

| Версия | Строк | MD5 | Изменение |
|---|---:|---|---|
| v1 | 14 176 | `cdd3248b2288aad9344a518523dc316a` | исходный датасет |
| v2 | 14 163 | `281ffae6e4e238e181d19c49b8410db1` | удалены 13 неполных строк скриптом `scripts/clean_dataset.py` |

Воспроизводимость проверена в отдельном чистом клоне `HW1-dvc-check`: после checkout Git-версии команда `dvc pull` восстановила соответствующий файл из remote. Тот же MD5 вычисляется при обучении и сохраняется в параметре MLflow `data_md5`, поэтому запуск однозначно связан с версией данных.

![MLflow run на DVC v1](docs/screens/hw3-data-md5-v1.jpg)

![MLflow run на DVC v2](docs/screens/hw3-data-md5-v2.jpg)

Сырые выводы DVC:

```text
$ uv run dvc push
Everything is up to date.

$ uv run dvc diff c6a94af 8723668
Modified:
    data/logP-14000.csv

files summary: 1 modified

$ git -C ../HW1-dvc-check log -1 --oneline
8723668 Add: remove incomplete rows from training data
$ uv run --directory ../HW1-dvc-check dvc pull
Everything is up to date.
$ md5sum ../HW1-dvc-check/data/logP-14000.csv
281ffae6e4e238e181d19c49b8410db1  ../HW1-dvc-check/data/logP-14000.csv
```

### 3. Эксперименты и регистрация моделей

`python -m logp.train` проверяет контракт данных, делает детерминированный split с `random_state=42`, обучает sklearn Pipeline и записывает в эксперимент `logp-training`:

- параметры модели, seed, путь и MD5 данных
- метрики MAE, RMSE и R²
- паспорт `metadata.json`
- график `prediction_vs_actual.png`
- сериализованную модель в `logp-model` Model Registry

Проведены пять запусков:

| Версия Registry | Данные | `max_iter` | MAE | Результат гейта |
|---|---|---:|---:|---|
| v1 | DVC v2 | 300 | 0,4601 | первый `champion` |
| v2 | DVC v2 | 20 | 0,7369 | не продвинута |
| v3 | DVC v2 | 500 | 0,4337 | новый `champion` |
| v4 | DVC v1 | 20 | 0,7286 | не продвинута, `challenger` |
| v5 | DVC v2 | 300 | 0,4601 | общий holdout с v3, не продвинута |

В старой реализации MAE кандидата сравнивалась с метрикой из run champion, поэтому при смене DVC-версии holdout отличался. Теперь код сначала разрешает alias в номер champion, загружает `models:/logp-model/<version>` и прогоняет champion и кандидата по одному `x_test/y_test` текущего запуска. В MLflow пишутся `champion_mae_same_holdout`, `mae_gain_vs_champion` и тег `gate.holdout`.

Порог измерен скриптом `scripts/estimate_gate_min_gain.py`: меняется только seed разбиения, а модель и её seed фиксированы. Диапазон пяти MAE равен `0.013098`, поэтому он округлён вверх до шага 0.005: `GATE_MIN_GAIN=0.015`.

```json
{"data_md5":"281ffae6e4e238e181d19c49b8410db1","max_iter":500,"model_seed":42,"split_seeds":[40,41,42,43,44],"mae":[0.432875,0.441587,0.433695,0.445973,0.441751],"mean":0.439176,"population_std":0.005067,"range":0.013098,"recommended_min_gain":0.015}
```

Реальный run исправленного гейта зарегистрировал v5 как `challenger`, но оставил v3 в `champion`:

```json
{"run_id":"8664c03231fa4bff9e90230249e1a9ce","version":"5","mae":0.4601,"data_md5":"281ffae6e4e238e181d19c49b8410db1","champion_before":"3","champion_mae_same_holdout":0.43369492861237885,"min_gain":0.015,"promoted":false}
```

![Прогоны эксперимента logp-training](docs/screens/hw3-mlflow-runs.jpg)

![Версии и алиасы Model Registry](docs/screens/hw3-model-registry.jpg)

### 4. Использование Registry в сервисе

В Kubernetes заданы `MODEL_NAME=logp-model`, `MODEL_ALIAS=champion` и адрес MLflow. При старте `model_store.py` сначала разрешает алиас в конкретную Model Version, а затем загружает модель и паспорт по зафиксированным номеру версии и `run_id`. Поэтому перемещение алиаса во время загрузки не может смешать модель одной версии с метаданными другой

Endpoint `/health` показывает фактически загруженную версию, например `logp-model-v3`. Перемещение алиаса само по себе не меняет уже работающий процесс: для применения новой версии выполняется rollout deployment. При автономном запуске без `MODEL_NAME` сохранён fallback на локальный joblib из ДЗ 1

Тесты `tests/test_model_store.py` проверяют разрешение алиаса, загрузку конкретной версии и локальный fallback

```text
$ curl -s http://logp.localhost/health
{"status":"ok","model_version":"logp-model-v3","app_version":"1.0","log_level":"INFO"}
```

### 5. Проверка отката

Для контролируемого отката алиас `champion` был перемещён с v3 на v1, после чего выполнен restart deployment. Новые pod загрузили v1, а `/health` вернул `logp-model-v1`. Измеренное время от переключения до готового rollout составило 13,445 секунды. Затем алиас возвращён на v3 и повторный rollout подтвердил `logp-model-v3`

Это разделяет выпуск модели и образа приложения: для отката модели не требуется собирать новый Docker-образ, достаточно вернуть алиас и перезапустить реплики.

### 6. CI/CD

После tests job build публикует неизменяемый образ. Job deploy выполняется на self-hosted runner с меткой kind, потому что только он имеет доступ к локальному Docker daemon и кластеру kind.

![Self-hosted runner с меткой kind](docs/screens/hw3-runner.png)

Deploy:

1. экспортирует kubeconfig существующего кластера
2. скачивает SHA-образ из GHCR и загружает его в kind
3. создаёт Kubernetes Secret из GitHub Secret DB_PASSWORD
4. применяет PostgreSQL и манифесты сервиса
5. ждёт rollout двух реплик
6. проверяет `/health`, контракт `/v1/predict` и появление строки именно этого запроса в PostgreSQL

Запись лога выполняется через BackgroundTask, поэтому smoke использует ограниченный polling до 20 секунд, а не фиксированный `sleep`

![Зелёный CI/CD ДЗ 3](docs/screens/hw3-ci-success.png)

### 7. HPA и нагрузка

Metrics Server установлен chart `metrics-server` 3.14.0 с `--kubelet-insecure-tls`, необходимым для самоподписанного kubelet-сертификата kind. HPA держит от 2 до 6 реплик и целится в 60% CPU от request 100m.

| Пользователи | Максимум реплик | p95 `/v1/predict` | Максимум CPU/pod | Ошибки |
|---:|---:|---:|---:|---:|
| 5 | 4 | 14 мс | 176m | 0% |
| 10 | 6 | 14 мс | 206m | 0% |
| 20 | 6 | 800 мс | 477m | 1,09% POST |

События `SuccessfulRescale` зафиксировали рост сначала до 4, затем до 6 реплик. После остановки нагрузки CPU упал до 2%, но возврат с 6 до 2 произошёл примерно через 5 минут 50 секунд из-за окна стабилизации scale-down. Пиковая память составила 218Mi; request увеличен с 256Mi до 320Mi, то есть до пика плюс примерно треть запаса. Полный протокол: [`docs/hpa-results.md`](docs/hpa-results.md)

Контрольный повтор 20-user прогона 29.11 одновременно фиксировал HPA и `RESTARTS`:

```text
10:55:04  cpu: 368%/60%  replicas: 4
logp-service-...-8v926   false  0  Running
logp-service-...-mtcdt   false  0  Running
10:55:19  cpu: 307%/60%  replicas: 6

SuccessfulRescale  New size: 4; cpu resource utilization above target
SuccessfulRescale  New size: 6; cpu resource utilization above target
SuccessfulRescale  New size: 2; all metrics below target

POST /v1/predict  5189 requests  0 failures  median 12 ms  p95 18 ms
```

До и после повтора у старых pod счётчики остались `0` и `2`, у четырёх новых pod — `0`: OOMKilled и CrashLoopBackOff не было. События `Startup probe ... connection refused` появились только до готовности новых процессов и не включали их в Service. После окна стабилизации HPA удалил четыре временных pod и вернулся к двум репликам. Старые 40 ответов 502 не воспроизвелись, поэтому по сохранённой ранее агрегированной статистике их точную причину доказать нельзя; повтор исключил версию о рестартах/OOM под нагрузкой.

### 8. Ответы на восемь вопросов

1. `tests` и `build` не требуют доступа к домашней сети, поэтому выполняются на изолированных GitHub-hosted runner. Локальный kind находится за NAT и недоступен входящему соединению из GitHub; альтернативы -- публичный API Kubernetes, VPN/tunnel или GitOps-агент внутри сети. Self-hosted runner выбран потому, что сам устанавливает исходящее соединение с GitHub и уже находится рядом с кластером.

2. `--network kind` даёт runner DNS и сетевой путь до `logp-control-plane`; без него smoke и внутренний kubeconfig не достигнут узел. Docker socket нужен для `docker pull`, `kind load` и управления контейнером kind. `--group-add 0` добавляет процесс runner в группу сокета с GID 0, без этого Docker CLI получает `permission denied`

3. Обычный `kubectl create secret` работает только один раз и на втором deploy завершается с `AlreadyExists`. `--dry-run=client -o yaml | kubectl apply -f -` формирует декларативный Secret и идемпотентно создаёт или обновляет его

4. `challenger` -- последняя проверяемая версия, а `champion` -- версия, прошедшая гейт и используемая production-сервисом. Алиас позволяет переключить модель без изменения конфигурации и образа, номер версии пришлось бы менять при каждом выпуске. Откат алиаса меняет модель после restart pod, а `rollout undo` возвращает весь предыдущий шаблон Deployment и образ кода

5. Если `champion` ещё не существует, приложение упадёт при startup на запросе к Registry. В k9s будет `CrashLoopBackOff`, readiness останется false; CI остановится на `kubectl rollout status`, а `--previous`-лог покажет `Registered Model` или alias not found

6. Браузер идёт на host port 80, проброшенный kind в node port 30080, затем в Traefik, по Ingress -- в Service MLflow:5000 и pod MLflow:5000. `allowed-hosts` разрешает нужный Host header, а `cors-allowed-origins` разрешает браузерные запросы UI с `http://mlflow.localhost`. Проброс порта задаётся при создании node-контейнера kind; существующему контейнеру Docker нельзя добавить port mapping

7. В повторном прогоне перед масштабированием было 4 реплики и 368% CPU при цели 60%: `ceil(4 × 368 / 60) = 25`, но `maxReplicas=6`, поэтому следующее событие выставило 6 реплик. Вверх контроллер реагировал за интервалы сбора метрик, вниз ждал около пяти минут из-за окна стабилизации, чтобы не дёргать реплики на коротких провалах

8. Git хранит код, `.dvc`-указатель с MD5 и конфигурацию remote, DVC storage хранит байты CSV. Для версии модели N нужно открыть её run в MLflow, взять `data_md5`, найти Git-коммит с таким MD5 в `.csv.dvc`, checkout этого указателя и выполнить `dvc pull`/`dvc checkout`. Полученный файл проверяется тем же MD5, поэтому восстанавливаются именно обучающие данные версии N

### 9. Три обязательных красных прогона

| Поломка | Красный прогон | Зелёный после исправления |
|---|---|---|
| Отсутствующий alias модели | [`44932311470`](https://github.com/SuperStas22/mlpro/actions/runs/44932311470) | [`44932740245`](https://github.com/SuperStas22/mlpro/actions/runs/44932740245) |
| Неверный `KIND_CLUSTER` | [`44932921787`](https://github.com/SuperStas22/mlpro/actions/runs/44932921787) | [`44933072957`](https://github.com/SuperStas22/mlpro/actions/runs/44933072957) |
| Несовпадающий host Ingress | [`44934594896`](https://github.com/SuperStas22/mlpro/actions/runs/44934594896) | [`44934815516`](https://github.com/SuperStas22/mlpro/actions/runs/44934815516) |

1. Для первой поломки `MODEL_ALIAS` был заменён на несуществующий `prod`. Поды падали при startup, rollout завершился строками `error: timed out waiting for the condition` и `Process completed with exit code 1`. Точное исключение MLflow воспроизведено тем же запросом к Registry: `mlflow.exceptions.RestException: INVALID_PARAMETER_VALUE: Registered model alias prod not found.` Возврат `champion` восстановил deploy. Старый diagnostics выбрал предыдущий Ready pod через `kubectl logs deployment/...`, поэтому traceback нового CrashLoop-pod в run не попал; workflow исправлен и теперь обходит все pod по label.

2. Для второй поломки `KIND_CLUSTER` был заменён на `logp-missing`. Шаг `Connect runner to kind` напечатал: `ERROR: could not locate any control plane nodes for cluster named 'logp-missing'. Use the --name option to select a different cluster`. Возврат имени `logp` исправил запуск.

3. Для третьей поломки Ingress принимал `logp-broken.localhost`, а smoke обращался с host `logp.localhost`. Deploy прошёл, но smoke получил от Traefik `curl: (22) The requested URL returned error: 404`; после 11 ограниченных попыток job завершился с exit code 1. Одинаковый host в Ingress и smoke вернул зелёный прогон.

### 10. Журнал проблем ДЗ 3

1. Новая реплика попала в CrashLoopBackOff после первого CI deploy. В kubectl logs --previous приложение завершалось на db.init() с `password authentication failed for user postgres`. Workflow обновил logp-secrets, но существующий PostgreSQL был ранее инициализирован с другим паролем: смена Secret не меняет пароль внутри уже созданной БД. Сравнение SHA-256 без вывода значений подтвердило несовпадение. GitHub Secret DB_PASSWORD синхронизирован с паролем работающего PostgreSQL, после чего повторный main-run успешно заменил обе реплики. Старые pod оставались Ready, поэтому сервис во время диагностики отвечал

2. Первая Ingress-поломка [`44933311759`](https://github.com/SuperStas22/mlpro/actions/runs/44933311759) повторяла 404 с экспоненциальными паузами почти 10 минут и закончилась `The operation was canceled`; runner затем убил orphan-процессы `curl` и `tee`. В `ba8c77b` добавлены `--retry-delay 1 --retry-max-time 30`, поэтому повторная поломка [`44934594896`](https://github.com/SuperStas22/mlpro/actions/runs/44934594896) дала те же 404, но завершилась примерно за 10 секунд и сохранила диагностическое время job.


---

## Отчёт по ДЗ 2: CI/CD

### Чекпоинты

| Пункт | Ссылка |
|---|---|
| Зелёный pipeline `tests -> build -> deploy` | [Actions run 43630510183](https://github.com/SuperStas22/mlpro/actions/runs/43630510183) |
| GHCR-образ с SHA-тегами | [package `mlpro`](https://github.com/SuperStas22/mlpro/pkgs/container/mlpro), финальный тег `sha-2a8297925ad713cb97431a4c159d6d0f6d92ba28` |
| Pull request: красный тест, затем зелёный | [PR #1](https://github.com/SuperStas22/mlpro/pull/1), [красный](https://github.com/SuperStas22/mlpro/actions/runs/43616073692), [зелёный](https://github.com/SuperStas22/mlpro/actions/runs/43616318074) |
| Конфиг: неверный `MODEL_PATH` | [красный](https://github.com/SuperStas22/mlpro/actions/runs/43618595619), [зелёный](https://github.com/SuperStas22/mlpro/actions/runs/43626012742) |
| Secret: неверный `secretRef` | [красный](https://github.com/SuperStas22/mlpro/actions/runs/43626437640), [зелёный](https://github.com/SuperStas22/mlpro/actions/runs/43627794053) |
| Ресурсы: невозможный memory request | [красный](https://github.com/SuperStas22/mlpro/actions/runs/43628261838), [зелёный](https://github.com/SuperStas22/mlpro/actions/runs/43630510183) |

### Три красных прогона

1. **Конфиг.** Красным стал job `deploy`, шаг `Deploy service`: rollout не завершился за 180 секунд. В диагностике поды перезапускались, а в логах был FileNotFoundError для artifact/missing-model.joblib: приложение падало в lifespan при загрузке модели. Статус подов CrashLoopBackOff

2. **Secret.** Красным стал job `deploy`, шаг `Deploy service`. Под был назначен на узел, но остался в CreateContainerConfigError с Restart Count: 0: контейнер не запускался. kubectl describe показал обязательный secretRef на отсутствующий logp-secret-missing

3. **Ресурсы.** Красным стал job `deploy`, шаг `Deploy service`. Поды остались в Pending, Node был пустой, а PodScheduled=False. В Events scheduler напечатал 0/1 nodes are available: 1 Insufficient memory, то есть ни один узел не мог удовлетворить memory request

### Ответы на семь вопросов

1. В [первом build](https://github.com/SuperStas22/mlpro/actions/runs/43617157255) шёл 94 секунды, а в [следующем](https://github.com/SuperStas22/mlpro/actions/runs/43618005357) 58 секунд. Из кэша взят слой RUN uv sync --frozen --no-dev --no-install-project, потому что перед ним Dockerfile копирует только неизменившиеся pyproject.toml и uv.lock; код копируется позже и не сбрасывает кэш зависимостей

2. Поды в ImagePullBackOff появляются между kubectl apply и kubectl set image: первый ReplicaSet ещё пытается запустить placeholder-образ logp-service:1.0, которого нет в registry узла. Затем set image создаёт актуальный ReplicaSet с загруженным SHA-образом, и rollout успешно завершается, поэтому старые поды не делают job красным

3. Пароль задаётся в Settings -> Secrets and variables -> Actions как DB_PASSWORD. GitHub подставляет его в env шага Create application secret, kubectl create secret создаёт logp-secrets, а secretRef передаёт DATABASE_URL в env контейнера. В ConfigMap пароль класть нельзя: его значение будет обычным открытым текстом в манифесте и Git-истории

4. Если убрать needs: tests, build сможет начаться параллельно с тестами. При сломанной валидации или ошибке логирования образ успеет попасть в GHCR до падения pytest, следующий deploy может выкатить заведомо непроверенный код

5. На pull request выполняется только tests, потому что у build стоит if: github.ref == 'refs/heads/main'. deploy зависит от пропущенного build. Так PR быстро проверяется без публикации лишних образов и без выката неслитого кода

6. pg_advisory_xact_lock(7001) сериализует инициализацию схемы на время транзакции. Без него две Kubernetes-реплики API, одновременно запущенные на пустой базе, могут одновременно выполнять DDL и создать гонку, сейчас вторая реплика ждёт коммита первой

7. Порядок по жизни пода: Pending -> CreateContainerConfigError -> CrashLoopBackOff. В Pending scheduler ещё не нашёл узел, при CreateContainerConfigError узел уже назначен, но kubelet не может собрать env из Secret; в CrashLoopBackOff контейнер уже запускался, но падает, а Kubernetes увеличивает паузу между перезапусками

### Звёздочки

**Быстрее.** В [первом build](https://github.com/SuperStas22/mlpro/actions/runs/43617157255) job занял 94 секунды, а Docker build  77 секунд при 0% кэша. В [финальном прогоне](https://github.com/SuperStas22/mlpro/actions/runs/43630510183) job build занял 23 секунды, сама сборка  6 секунд при 44% кэша. Выигрыш дали GHA-кэш BuildKit и порядок Dockerfile: lock-файлы копируются и зависимости ставятся до копирования часто меняющегося src/

**Диагностика богаче.** Шаг Diagnostics печатает поды, describe, отсортированные Events, текущие и previous-логи контейнера. Его вывода хватило, чтобы различить [падение приложения](https://github.com/SuperStas22/mlpro/actions/runs/43618595619), [отсутствующий Secret](https://github.com/SuperStas22/mlpro/actions/runs/43626437640) и [отказ scheduler](https://github.com/SuperStas22/mlpro/actions/runs/43628261838)

### Журнал проблем

1. После обновления зависимостей TestClient зависал на lifespan. В lock-файле оказались FastAPI 0.162.2 и Starlette 1.10.0, а Starlette предупреждала о deprecated fallback на httpx. Добавил httpx2 в dev-зависимости и обновил uv.lock, в CI все 10 тестов проходят

2. Локальный integration-запуск первоначально пытался подключиться к localhost:5432, но compose-база не публиковала этот порт на host. Для локальной проверки использовал адрес контейнера, в Actions-сервисе порт явно опубликован как 5432:5432

---

**Отчёт по ДЗ 1**  
**Чекпоинты базовой части**  
**pytest**: 8 тестов, все зелёные.  
![pytest](docs/screens/tests.png)

**SELECT из таблицы логов** после `docker compose up`: в таблице видно и успешные запросы, и 422.  
![select](docs/screens/bad_request.png)

**kind**: kubectl get deploy,pods с 2/2 Running и ответ `/v1/predict` через port-forward.  
![kind](docs/screens/req_for_k8s.png)

**k9s** с подами сервиса.  
![k9s](docs/screens/k9s.png)

**Журнал проблем – тут тольок звездочки, можно не смотреть**  
**1. Нагрузка упёрлась в 46 RPS, а время самой модели выросло в 18 раз.**  
   
 Первый прогон locust: при 50 пользователях медиана 840 мс, при 100 пользователях 2 с, RPS не растёт.  
   
 Медиана `latency_ms` из таблицы логов (а это только сборка DataFrame и `predict`, без сети и очереди) была \~47 мс  
   
 в прогоне на 10 пользователей и \~850 мс в прогонах на 50 и 100. Значит, тормозит сама модель, а не очередь перед ней.  
   
 `threadpoolctl.threadpool_info()` в контейнере показал `libgomp` с `num_threads: 32`: `HistGradientBoostingRegressor`  
   
 на каждый `predict` поднимает OpenMP на все ядра машины, а uvicorn выполняет до 40 запросов параллельно в пуле потоков.  
   
 Получается 40 × 32 потоков на 32 ядра, и они мешают друг другу.  
   
 Починил: `ENV OMP_NUM_THREADS=1` в Dockerfile, параллелим запросами, а не внутри одного предсказания.  
   
 Заодно уменьшил модель: 300 деревьев с `learning_rate=0.1` вместо 600 с 0.05 дают тот же R² (0.879 против 0.880),  
   
 а одна строка предсказывается за 3 мс вместо 5,4. Итог: 146 RPS вместо 46, медиана при 10 пользователях 7 мс вместо 46.  
   
 Сырые CSV до исправления лежат в `docs/loadtest/before_omp/`.  
**2. Скрипт замера батча получал `HTTP Error 502: Bad Gateway`.**  
   
 На машине в окружении `http_proxy=http://127.0.0.1:2080`, а в `no_proxy` записано `127.0.0.1/8`.  
   
 `requests` (на нём locust) понимает CIDR и идёт напрямую, `urllib` нет: он отправил запрос в прокси, а тот ответил 502.  
   
 После обхода прокси всплыло второе: одна строка с клиента занимала 64 мс при 5,7 мс на сервере.  
   
 `http.client` отправляет заголовки и тело двумя пакетами, и связка Nagle + delayed ACK добавляет \~40 мс.  
   
 Перешёл на `httpx.Client(trust_env=False)` с keep-alive: 6,4 мс.  
**3. Предупреждение в выводе pytest.** Starlette пишет `Using httpx with starlette.testclient is deprecated`.  
   
 Фильтр `ignore::DeprecationWarning` не сработал: это `StarletteDeprecationWarning`, наследник `UserWarning`.  
   
 Отфильтровал по тексту сообщения в `pyproject.toml`; на работу `TestClient` это не влияет.  
**4. Не ошибки, но выглядят как ошибки.**  
   
 `docker build` пишет `DEPRECATED: The legacy builder is deprecated`: на этой машине нет плагина buildx, сборка  
   
 идёт классическим сборщиком и работает. `kubectl rollout undo` предупреждает про `last-applied-configuration`:  
   
 откат меняет деплоймент в обход `kubectl apply`, после отката образ снова 1.0, как в манифесте, так что  
   
 следующий `kubectl apply -f k8s/` ничего не сломает.  
**Звёздочка 1: нагрузочное тестирование**  
`locustfile.py`: пользователь с паузой 0,1–0,5 с, POST `/v1/predict` с весом 10 (ибупрофен с немного изменёнными  
   
 дескрипторами, чтобы запросы различались) и GET `/health` с весом 1. Нагрузка на compose-версию, команды как в задании,  
   
 CSV в `docs/loadtest/`. Латентность в таблице для `/v1/predict`, RPS суммарный.  
  
|  |  |  |  |  |  |  
| - | - | - | - | - | - |  
| **Пользователи** |  **RPS** |  **median, мс** |  **p95, мс** |  **max, мс** |  **Ошибки** |  
| 10 |  32,2 |  7 |  17 |  108 |  0 % |  
| 50 |  138,0 |  46 |  120 |  230 |  0 % |  
| 100 |  145,8 |  380 |  540 |  835 |  0 % |  
  
   
До исправления OpenMP (проблема 1), для сравнения:  
  
|  |  |  |  |  |  |  
| - | - | - | - | - | - |  
| **Пользователи** |  **RPS** |  **median, мс** |  **p95, мс** |  **max, мс** |  **Ошибки** |  
| 10 |  28,1 |  46 |  98 |  240 |  0 % |  
| 50 |  45,9 |  840 |  940 |  1184 |  0 % |  
| 100 |  45,5 |  2000 |  2200 |  2508 |  0 % |  
  
   
Выводы. При 10 пользователях сервис почти простаивает: они просят \~32 RPS, и все получают. При 50 пользователях спрос  
   
 (\~140 RPS) сравнялся с пропускной способностью, появилась очередь: медиана выросла с 7 до 46 мс, p95 оторвался до 120 мс.  
   
 От 50 к 100 пользователям RPS почти не вырос (138 → 146): сервис это один процесс uvicorn, и почти весь путь запроса  
   
 (pydantic, pandas, обход 300 деревьев) держит GIL. По `docker stats` под нагрузкой контейнер занимает 1,2–1,4 ядра  
   
 из 32, на запрос выходит \~7 мс, отсюда потолок \~145 RPS. Всё, что сверху, становится  
   
 ожиданием в очереди: по закону Литтла 100 / 146 − 0,3 с паузы ≈ 0,38 с, ровно медиана. Ошибок нет ни в одном прогоне:  
   
 запросы ждут, но не отваливаются. Дальше масштабироваться надо процессами (`uvicorn --workers N`) или репликами.  
**Звёздочка 2: батч-эндпоинт**  
`POST /v1/predict/batch`: `rows: list[Features]` от 1 до 1000, все строки собираются в один DataFrame,  
   
 модель вызывается один раз. Замер: `uv run python scripts/bench_batch.py`, медиана из 15 повторов на compose-версии  
   
 (результат в `docs/loadtest/batch.txt`).  
  
|  |  |  |  
| - | - | - |  
|   |  **latency_ms (сервис)** |  **wall, мс (клиент)** |  
| 1 строка |  4,83 |  6,42 |  
| 500 строк |  21,81 |  29,99 |  
  
   
500 строк дороже одной всего в 4,5 раза: \~44 мкс на строку против 4,8 мс на одиночный запрос. Почти всё время  
   
 одиночного запроса это фиксированная плата за вызов: сборка DataFrame, проверки sklearn в пайплайне и проход Python-кода  
   
 по 300 деревьям, а сам спуск строки по дереву в Cython занимает наносекунды, поэтому каждая следующая строка добавляет  
   
 лишь \~34 мкс.  
**Звёздочка 3: выкат новой версии и откат**  
Видимое отличие 1.1: поле `app_version` в `/health`. Версия задаётся при сборке (`ARG APP_VERSION` в Dockerfile),  
   
 код тот же.  
```  
docker build --build-arg APP_VERSION=1.1 -t logp-service:1.1 .  
 kind load docker-image logp-service:1.1 --name logp  
 kubectl set image deploy/logp-service api=logp-service:1.1  
 kubectl annotate deploy/logp-service kubernetes.io/change-cause="1.1: app_version в /health" --overwrite  
 kubectl rollout status deploy/logp-service  
 kubectl rollout undo deploy/logp-service  
 kubectl rollout history deploy/logp-service  
   
```  
```  
REVISION  CHANGE-CAUSE  
 2         1.1: app_version в /health  
 3         1.0: базовая версия  
   
```  
Чтобы проверить, что сервис не замолкал, внутри кластера работал под-пробник: 10 раз в секунду GET `/health`  
   
 через Service (через port-forward так не проверить: он привязан к одному поду и рвётся, когда этот под удаляют).  
```  
kubectl run probe --image=logp-service:1.0 --image-pull-policy=Never --restart=Never --command -- python -c "  
 import json, time, urllib.request  
 while True:  
     try:  
         with urllib.request.urlopen('http://logp-service/health', timeout=2) as r:  
             print(time.strftime('%H:%M:%S'), r.status, json.load(r)['app_version'], flush=True)  
     except Exception as e:  
         print(time.strftime('%H:%M:%S'), 'ERR', type(e).__name__, e, flush=True)  
     time.sleep(0.1)  
 "  
   
```  
За время выката и отката пробник получил около тысячи ответов, ни одной ошибки (`docs/rollout/probe.log`).  
   
 Во время выката поды менялись по одному (`docs/rollout/pods_watch.txt`): рядом с двумя старыми поднимался новый,  
   
 проходил readiness на `/ready`, и только после этого один старый уходил в Terminating; так дважды. Около пяти секунд  
   
 пробник получал вперемешку 1.0 и 1.1, потом только 1.1. Откат вернул прежний ReplicaSet с образом 1.0:  
   
 в истории он стал ревизией 3, а ревизия 1 исчезла, потому что это тот же шаблон пода.  
   
 Сервис не молчал, потому что `maxUnavailable: 0` не даёт убрать старый под, пока новый не готов, readiness-проба  
   
 не пускает трафик в под до загрузки модели, а `preStop: sleep 5` держит уходящий под живым, пока Service убирает его  
   
 из эндпоинтов.  
