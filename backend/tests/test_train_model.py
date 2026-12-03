from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np


TRAINER_PATH = Path(__file__).resolve().parents[2] / "scripts" / "train_model.py"
SPEC = importlib.util.spec_from_file_location("train_model", TRAINER_PATH)
assert SPEC is not None and SPEC.loader is not None
TRAINER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TRAINER)


def test_model_document_converts_numpy_vocabulary_indices_to_json_integers() -> None:
    word = SimpleNamespace(
        vocabulary_={"word": np.int64(0)},
        idf_=np.array([1.0]),
    )
    char = SimpleNamespace(vocabulary_={}, idf_=np.array([]))
    features = SimpleNamespace(transformer_list=[("word", word), ("char", char)])
    classifier = SimpleNamespace(coef_=np.array([[1.0]]), intercept_=np.array([0.0]))
    model = SimpleNamespace(
        named_steps={"features": features, "classifier": classifier}
    )

    document = TRAINER._model_document(model)

    assert type(document["word"]["vocabulary"]["word"]) is int
