"""Pandera-схема проверяется в CI на маленьких данных, без DVC-файла."""

import pandas as pd
import pandera.pandas as pa
import pytest

from logp.data import EXPORT, ROWS


@pytest.fixture()
def clean_rows():
    return pd.DataFrame(
        [
            {
                "SMILES": "CCO",
                "MolWt": 46.069,
                "HeavyAtomCount": 3,
                "NumHeteroatoms": 1,
                "fr_halogen": 0,
                "NumHDonors": 1,
                "NumHAcceptors": 1,
                "TPSA": 20.23,
                "MolMR": 12.76,
                "NumRotatableBonds": 0,
                "RingCount": 0,
                "NumAromaticRings": 0,
                "FractionCSP3": 1.0,
                "MaxPartialCharge": 0.04,
                "MinPartialCharge": -0.40,
                "logP": -0.3,
                "halogen_group": "none",
            },
            {
                "SMILES": "CCCl",
                "MolWt": 64.515,
                "HeavyAtomCount": 3,
                "NumHeteroatoms": 1,
                "fr_halogen": 1,
                "NumHDonors": 0,
                "NumHAcceptors": 0,
                "TPSA": 0.0,
                "MolMR": 15.2,
                "NumRotatableBonds": 0,
                "RingCount": 0,
                "NumAromaticRings": 0,
                "FractionCSP3": 1.0,
                "MaxPartialCharge": 0.12,
                "MinPartialCharge": -0.18,
                "logP": 1.5,
                "halogen_group": "contains_halogen",
            },
        ]
    )


def test_valid_rows_pass(clean_rows):
    ROWS.validate(clean_rows, lazy=True)


def test_impossible_molecular_weight_is_caught(clean_rows):
    bad = clean_rows.assign(MolWt=5000.0)
    with pytest.raises(pa.errors.SchemaErrors) as error:
        ROWS.validate(bad, lazy=True)
    assert set(error.value.failure_cases["column"]) == {"MolWt"}


def test_unknown_category_is_caught(clean_rows):
    bad = clean_rows.assign(halogen_group="unknown")
    with pytest.raises(pa.errors.SchemaErrors) as error:
        ROWS.validate(bad, lazy=True)
    assert set(error.value.failure_cases["column"]) == {"halogen_group"}


def test_small_export_is_rejected(clean_rows):
    with pytest.raises(pa.errors.SchemaErrors) as error:
        EXPORT.validate(clean_rows, lazy=True)
    assert "число уникальных молекул вне диапазона 13000..16000" in set(error.value.failure_cases["check"])
