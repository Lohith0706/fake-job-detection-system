from __future__ import annotations

import sys

from jobguard.models import JobPosting, SignalResult
from jobguard.signals.ml_text import MLTextSignal


def small_model() -> dict:
    return {
        "format_version": 1,
        "word": {
            "vocabulary": {"scam": 0},
            "idf": [1.0],
        },
        "char": {
            "vocabulary": {},
            "idf": [],
        },
        "coefficients": [2.0],
        "intercept": 0.0,
    }


def test_runtime_inference_uses_plain_python_and_returns_probability_score() -> None:
    signal = MLTextSignal(model=small_model())
    posting = JobPosting(
        title="Scam job",
        description="A normal description.",
    )

    result = signal.analyze(posting)

    assert result.score is not None
    assert 80.0 < result.score < 90.0
    assert result.reasons[0].code == "ML_TEXT_FRAUD"
    assert "sklearn" not in sys.modules
    assert "scipy" not in sys.modules


def test_low_fraud_probability_keeps_score_but_emits_no_risk_reason() -> None:
    model = small_model()
    model["coefficients"] = [-2.0]
    signal = MLTextSignal(model=model)

    result = signal.analyze(
        JobPosting(title="Scam job", description="A normal description.")
    )

    assert result.score is not None
    assert result.score < 35.0
    assert result.reasons == ()


def test_missing_model_returns_unavailable() -> None:
    signal = MLTextSignal(model_path="does-not-exist.json")

    assert signal.analyze(
        JobPosting(title="Engineer", description="Build software")
    ) == SignalResult.unavailable()


def test_model_requires_consistent_feature_dimensions() -> None:
    malformed = small_model()
    malformed["coefficients"] = []

    try:
        MLTextSignal(model=malformed)
    except ValueError as exc:
        assert "feature" in str(exc).lower()
    else:
        raise AssertionError("inconsistent model dimensions should be rejected")
