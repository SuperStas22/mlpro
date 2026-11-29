# HPA load-test results

Замеры выполнены через `http://logp.localhost`, Locust 2.47.0, длительность каждого
прогона 90 секунд. Метрики pod снимались командой `kubectl top pods` каждые пять секунд.

| Users | Replicas (max) | POST `/v1/predict` p95 | CPU/pod (max) | Memory/pod (max) | Errors |
|---:|---:|---:|---:|---:|---:|
| 5 | 4 | 14 ms | 176m | 210Mi | 0% |
| 10 | 6 | 14 ms | 206m | 207Mi | 0% |
| 20 | 6 | 800 ms | 477m | 218Mi | 1.09% POST (40 responses 502) |

События HPA после первого прогона:

```text
SuccessfulRescale  New size: 4; cpu resource utilization above target
SuccessfulRescale  New size: 6; cpu resource utilization above target
```

После остановки нагрузки utilization упал до 2%, но HPA уменьшил число реплик с 6 до 2
примерно через 5 минут 50 секунд из-за стандартного окна стабилизации scale-down.

Память достигала 218Mi. Исходный request 256Mi заменён на 320Mi: это наблюдаемый пик плюс
примерно треть запаса. CPU request оставлен 100m, потому что HPA использует его как базу для
целевых 60%, а limit 1 CPU защищает узел от одной зависшей реплики.

## Контрольный повтор 29.11.2026

20 пользователей, 90 секунд, одновременно снимались HPA и `RESTARTS` каждые 5 секунд.

```text
10:55:04  cpu: 368%/60%  replicas: 4
10:55:19  cpu: 307%/60%  replicas: 6
SuccessfulRescale  New size: 4; cpu resource utilization above target
SuccessfulRescale  New size: 6; cpu resource utilization above target
SuccessfulRescale  New size: 2; all metrics below target
POST /v1/predict  5189 requests  0 failures  median 12 ms  p95 18 ms
```

Расчёт последнего scale-up: `ceil(4 × 368 / 60) = 25`, затем ограничение
`maxReplicas=6`, что совпало с событием `New size: 6`.

У двух исходных pod `RESTARTS` остались 0 и 2 (оба старых рестарта были за четыре дня до
теста), у четырёх новых pod — 0. Событий OOMKilled и CrashLoopBackOff не было. Четыре
`Startup probe failed: connection refused` произошли до готовности новых процессов; эти pod
ещё не входили в Service. В повторе 502 не появились, поэтому старые 40 ответов 502 нельзя
надёжно связать с рестартами: агрегированный CSV не сохранил события и Traefik-логи того запуска.
После окна стабилизации HPA уменьшил Deployment с 6 до 2 реплик; это подтверждено событием
`SuccessfulRescale` и итоговым `kubectl get hpa` с `REPLICAS=2`.
