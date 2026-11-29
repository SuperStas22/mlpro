"""Оценить шум holdout MAE на пяти seed разбиения.

Модель и её random_state фиксированы: меняется только состав train/holdout.
Рекомендация округляет наблюдаемый диапазон MAE вверх до шага 0.005.
"""

import json
import math
import os
from statistics import mean, pstdev

from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split

from logp.train import DATA_PATH, FEATURES, MODEL_SEED, build_pipeline, file_md5, load_and_validate

SEEDS = [40, 41, 42, 43, 44]
MAX_ITER = int(os.getenv("MAX_ITER", "500"))


def main() -> None:
    frame = load_and_validate(DATA_PATH)
    scores = []
    for split_seed in SEEDS:
        x_train, x_test, y_train, y_test = train_test_split(
            frame[FEATURES],
            frame["logP"],
            test_size=0.2,
            random_state=split_seed,
        )
        model = build_pipeline(MAX_ITER, random_state=MODEL_SEED).fit(x_train, y_train)
        scores.append(float(mean_absolute_error(y_test, model.predict(x_test))))

    spread = max(scores) - min(scores)
    recommendation = math.ceil(spread / 0.005) * 0.005
    print(
        json.dumps(
            {
                "data_md5": file_md5(DATA_PATH),
                "max_iter": MAX_ITER,
                "model_seed": MODEL_SEED,
                "split_seeds": SEEDS,
                "mae": [round(score, 6) for score in scores],
                "mean": round(mean(scores), 6),
                "population_std": round(pstdev(scores), 6),
                "range": round(spread, 6),
                "recommended_min_gain": round(recommendation, 3),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
