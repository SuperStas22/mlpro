from types import SimpleNamespace

import pandas as pd
import pytest
from mlflow.exceptions import MlflowException

from logp import train


def test_load_champion_uses_resolved_version(monkeypatch):
    client = SimpleNamespace(
        get_model_version_by_alias=lambda name, alias: SimpleNamespace(version="7"),
    )
    loaded = {}
    model = object()

    def fake_load_model(uri):
        loaded["uri"] = uri
        return model

    monkeypatch.setattr(train.mlflow.sklearn, "load_model", fake_load_model)

    version, result = train.load_champion(client)

    assert version == "7"
    assert result is model
    assert loaded["uri"] == "models:/logp-model/7"


def test_load_champion_without_alias(monkeypatch):
    def missing_alias(name, alias):
        raise MlflowException("alias not found")

    client = SimpleNamespace(get_model_version_by_alias=missing_alias)
    monkeypatch.setattr(
        train.mlflow.sklearn,
        "load_model",
        lambda uri: pytest.fail("модель не должна загружаться без alias"),
    )

    assert train.load_champion(client) == (None, None)


def test_gate_compares_mae_on_same_holdout():
    holdout = pd.DataFrame({"x": [1, 2, 3]})

    class Candidate:
        def predict(self, features):
            assert features is holdout
            return [0.0, 1.0, 2.0]

    class Champion:
        def predict(self, features):
            assert features is holdout
            return [0.2, 1.2, 2.2]

    target = pd.Series([0.0, 1.0, 2.0])
    candidate_mae = train.mean_absolute_error(target, Candidate().predict(holdout))
    champion_mae = train.mean_absolute_error(target, Champion().predict(holdout))

    assert train.gate_decision(candidate_mae, champion_mae, min_gain=0.015)
    assert not train.gate_decision(0.19, 0.20, min_gain=0.015)
    assert train.gate_decision(0.19, None, min_gain=0.015)
