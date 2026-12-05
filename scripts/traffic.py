"""Генерировать запросы к logp-service через Ingress для Grafana и rollout-теста.

Пример:
    uv run python scripts/traffic.py --url http://logp.localhost --rps 5 --bad 0.02
"""

import argparse
import json
import random
import time
import urllib.error
import urllib.request

from logp.data import FEATURES, clean, load_raw

parser = argparse.ArgumentParser()
parser.add_argument("--url", default="http://logp.localhost")
parser.add_argument("--rps", type=float, default=5)
parser.add_argument("--bad", type=float, default=0.0, help="доля запросов с нарушенным RingCount")
args = parser.parse_args()

frame = clean(load_raw())
rows = []
for row in frame[FEATURES].to_dict("records"):
    rows.append({key: (None if value != value else value) for key, value in row.items()})

codes: dict[int, int] = {}
start = time.time()
while True:
    payload = dict(random.choice(rows))
    if random.random() < args.bad:
        payload["RingCount"] = 0
        payload["NumAromaticRings"] = 1
    request = urllib.request.Request(
        f"{args.url}/v1/predict",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            code = response.status
    except urllib.error.HTTPError as error:
        code = error.code
    except (urllib.error.URLError, OSError):
        code = 0
    codes[code] = codes.get(code, 0) + 1
    total = sum(codes.values())
    if total % 50 == 0:
        print(f"{total} запросов за {time.time() - start:.0f} с, коды {codes}", flush=True)
    time.sleep(1 / args.rps)
