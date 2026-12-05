"""Очистка и Pandera-проверка обучающей выгрузки logP.

Запуск отдельного шага validate:
    uv run python -m logp.data

При ошибке полный список failure_cases сохраняется артефактом MLflow, run получает
тег ``valid=false``, а процесс завершается с кодом 1.
"""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pandera.pandas as pa

RAW_PATH = Path(os.getenv("DATA_PATH", "data/logP-14000.csv"))
EXPERIMENT = os.getenv("MLFLOW_EXPERIMENT", "logp-training")

FEATURES = [
    "MolWt",
    "HeavyAtomCount",
    "NumHeteroatoms",
    "fr_halogen",
    "NumHDonors",
    "NumHAcceptors",
    "TPSA",
    "MolMR",
    "NumRotatableBonds",
    "RingCount",
    "NumAromaticRings",
    "FractionCSP3",
    "MaxPartialCharge",
    "MinPartialCharge",
]


def _consistent_descriptors(frame: pd.DataFrame) -> pd.Series:
    return (
        (frame["NumAromaticRings"] <= frame["RingCount"])
        & (frame["fr_halogen"] <= frame["NumHeteroatoms"])
        & (frame["NumHeteroatoms"] <= frame["HeavyAtomCount"])
        & (frame["MinPartialCharge"] <= frame["MaxPartialCharge"])
    )


# Строчные правила повторяют физические ограничения API, но применяются ко всей
# обучающей таблице. Более узкие границы опираются на фактический диапазон DVC v2.
ROWS = pa.DataFrameSchema(
    {
        "SMILES": pa.Column(str, checks=pa.Check.str_length(min_value=1, max_value=1000), unique=True),
        "MolWt": pa.Column(float, pa.Check.in_range(35, 1300)),
        "HeavyAtomCount": pa.Column(int, pa.Check.in_range(1, 100)),
        "NumHeteroatoms": pa.Column(int, pa.Check.in_range(0, 30)),
        "fr_halogen": pa.Column(int, pa.Check.in_range(0, 25)),
        "NumHDonors": pa.Column(int, pa.Check.in_range(0, 12)),
        "NumHAcceptors": pa.Column(int, pa.Check.in_range(0, 25)),
        "TPSA": pa.Column(float, pa.Check.in_range(0, 320)),
        "MolMR": pa.Column(float, pa.Check.in_range(0, 360)),
        "NumRotatableBonds": pa.Column(int, pa.Check.in_range(0, 40)),
        "RingCount": pa.Column(int, pa.Check.in_range(0, 12)),
        "NumAromaticRings": pa.Column(int, pa.Check.in_range(0, 10)),
        "FractionCSP3": pa.Column(float, pa.Check.in_range(0, 1)),
        "MaxPartialCharge": pa.Column(float, pa.Check.in_range(-1, 1)),
        "MinPartialCharge": pa.Column(float, pa.Check.in_range(-1, 1)),
        "logP": pa.Column(float, pa.Check.in_range(-6, 12)),
        "halogen_group": pa.Column(str, pa.Check.isin(["none", "contains_halogen"])),
    },
    checks=[pa.Check(_consistent_descriptors, error="несогласованные связанные молекулярные дескрипторы")],
    strict=True,
)

# Проверки всей выгрузки ловят усечение данных и сдвиг целевой величины. В DVC v2
# 14 139 уникальных молекул и медиана logP 1.99.
EXPORT = pa.DataFrameSchema(
    ROWS.columns,
    checks=[
        pa.Check(lambda frame: 13_000 <= len(frame) <= 16_000, error="число уникальных молекул вне диапазона 13000..16000"),
        pa.Check(lambda frame: 1.5 <= frame["logP"].median() <= 2.5, error="медиана logP вне диапазона 1.5..2.5"),
    ],
    strict=True,
)


def file_md5(path: Path) -> str:
    """Вернуть MD5 байтов — тот же идентификатор версии, который хранит DVC."""
    return hashlib.md5(path.read_bytes()).hexdigest()


def load_raw(path: Path = RAW_PATH) -> pd.DataFrame:
    return pd.read_csv(path)


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    """Оставить контракт модели, переименовать target и удалить дубли SMILES."""
    frame = raw.rename(columns={"Kow": "logP"}).drop_duplicates("SMILES").copy()
    frame["halogen_group"] = frame["fr_halogen"].gt(0).map({False: "none", True: "contains_halogen"})
    return frame[["SMILES", *FEATURES, "logP", "halogen_group"]].reset_index(drop=True)


def load_clean(path: Path = RAW_PATH) -> pd.DataFrame:
    return EXPORT.validate(clean(load_raw(path)), lazy=True)


def main() -> int:
    import mlflow

    raw = load_raw()
    frame = clean(raw)
    md5 = file_md5(RAW_PATH)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name="validate"):
        mlflow.log_params({"step": "validate", "data": str(RAW_PATH), "data_md5": md5})
        mlflow.log_metrics({"raw_rows": len(raw), "clean_rows": len(frame)})
        try:
            EXPORT.validate(frame, lazy=True)
        except pa.errors.SchemaErrors as error:
            failure_cases = error.failure_cases
            summary = failure_cases.groupby(["column", "check"], dropna=False).size().rename("cases").reset_index()
            with tempfile.TemporaryDirectory() as tmp:
                report = Path(tmp) / "failure_cases.csv"
                failure_cases.to_csv(report, index=False)
                mlflow.log_artifact(str(report))
            mlflow.log_metric("failed_checks", len(summary))
            mlflow.set_tag("valid", "false")
            print("Данные не прошли Pandera-проверку; failure_cases.csv сохранён в MLflow:")
            print(summary.to_string(index=False))
            return 1

        mlflow.set_tag("valid", "true")
        mlflow.log_metrics(
            {
                "unique_molecules": len(frame),
                "median_logp": float(frame["logP"].median()),
                "halogen_share": float(frame["fr_halogen"].gt(0).mean()),
            }
        )

    print(
        json.dumps(
            {
                "valid": True,
                "data_md5": md5,
                "raw_rows": len(raw),
                "clean_rows": len(frame),
                "median_logp": float(frame["logP"].median()),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
