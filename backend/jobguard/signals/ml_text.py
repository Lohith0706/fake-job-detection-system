"""Plain-Python inference for the exported TF-IDF/logistic-regression model."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

from ..config import DEFAULT_CONFIG
from ..models import JobPosting, Reason, SignalResult
from ..text_features import posting_text

SIGNAL_NAME = "ml"
REASON_CODE = "ML_TEXT_FRAUD"
DEFAULT_MODEL_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "ml_text_model.json"
)

_WORD_RE = re.compile(r"(?u)\b\w\w+\b")
_WHITESPACE_RE = re.compile(r"\s+")
_MODEL_VERSION = 1


def _validate_component(data: Any, name: str) -> Tuple[Dict[str, int], Tuple[float, ...]]:
    if not isinstance(data, Mapping):
        raise ValueError(f"{name} vectorizer must be an object")
    vocabulary = data.get("vocabulary")
    idf = data.get("idf")
    if not isinstance(vocabulary, Mapping) or not isinstance(idf, list):
        raise ValueError(f"{name} vectorizer needs vocabulary and idf")
    normalized_vocab: Dict[str, int] = {}
    for term, index in vocabulary.items():
        if not isinstance(term, str) or isinstance(index, bool) or not isinstance(index, int):
            raise ValueError(f"{name} vocabulary contains an invalid entry")
        normalized_vocab[term] = index
    expected = set(range(len(normalized_vocab)))
    if set(normalized_vocab.values()) != expected or len(idf) != len(normalized_vocab):
        raise ValueError(f"{name} feature dimensions are inconsistent")
    normalized_idf = []
    for value in idf:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} idf contains a non-numeric value")
        value = float(value)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{name} idf contains an invalid value")
        normalized_idf.append(value)
    return normalized_vocab, tuple(normalized_idf)


def _validated_model(model: Any) -> Dict[str, Any]:
    if not isinstance(model, Mapping) or model.get("format_version") != _MODEL_VERSION:
        raise ValueError("unsupported ML model format")
    word_vocab, word_idf = _validate_component(model.get("word"), "word")
    char_vocab, char_idf = _validate_component(model.get("char"), "char")
    coefficients = model.get("coefficients")
    intercept = model.get("intercept")
    if not isinstance(coefficients, list):
        raise ValueError("model coefficients must be a list")
    if len(coefficients) != len(word_idf) + len(char_idf):
        raise ValueError("model feature dimensions do not match coefficients")
    weights = []
    for value in coefficients:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("model coefficients must be numeric")
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("model coefficients must be finite")
        weights.append(value)
    if isinstance(intercept, bool) or not isinstance(intercept, (int, float)):
        raise ValueError("model intercept must be numeric")
    intercept = float(intercept)
    if not math.isfinite(intercept):
        raise ValueError("model intercept must be finite")
    return {
        "word_vocabulary": word_vocab,
        "word_idf": word_idf,
        "char_vocabulary": char_vocab,
        "char_idf": char_idf,
        "coefficients": tuple(weights),
        "intercept": intercept,
    }


@lru_cache(maxsize=4)
def _load_model_from_path(path: str) -> Optional[Dict[str, Any]]:
    """Load and validate a model once per process instead of once per request."""
    try:
        with Path(path).open(encoding="utf-8") as file:
            return _validated_model(json.load(file))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not load ML model from {path}") from exc


def _word_terms(text: str) -> Counter[str]:
    tokens = _WORD_RE.findall(text.lower())
    terms = Counter(tokens)
    terms.update(
        f"{first} {second}" for first, second in zip(tokens, tokens[1:])
    )
    return terms


def _char_terms(text: str) -> Counter[str]:
    normalized = _WHITESPACE_RE.sub(" ", text.lower())
    terms: Counter[str] = Counter()
    for size in range(3, 6):
        terms.update(
            normalized[start : start + size]
            for start in range(max(0, len(normalized) - size + 1))
        )
    return terms


def _normalized_vector(
    terms: Counter[str],
    vocabulary: Mapping[str, int],
    idf: Tuple[float, ...],
) -> Dict[int, float]:
    weighted: Dict[int, float] = {}
    for term, frequency in terms.items():
        index = vocabulary.get(term)
        if index is not None:
            weighted[index] = frequency * idf[index]
    norm = math.sqrt(sum(value * value for value in weighted.values()))
    if norm:
        return {index: value / norm for index, value in weighted.items()}
    return {}


class MLTextSignal:
    """Score posting text with a compact JSON model, without ML runtime libraries."""

    name = SIGNAL_NAME

    def __init__(
        self,
        model: Optional[Mapping[str, Any]] = None,
        model_path: Path | str = DEFAULT_MODEL_PATH,
    ) -> None:
        if model is not None:
            self._model: Optional[Dict[str, Any]] = _validated_model(model)
            return
        path = Path(model_path)
        self._model = _load_model_from_path(str(path.resolve()))

    def analyze(self, posting: JobPosting) -> SignalResult:
        model = self._model
        text = posting_text(posting)
        if model is None or not text:
            return SignalResult.unavailable()

        word_features = _normalized_vector(
            _word_terms(text),
            model["word_vocabulary"],
            model["word_idf"],
        )
        char_features = _normalized_vector(
            _char_terms(text),
            model["char_vocabulary"],
            model["char_idf"],
        )
        coefficients = model["coefficients"]
        decision = model["intercept"]
        decision += sum(
            value * coefficients[index]
            for index, value in word_features.items()
        )
        char_offset = len(model["word_idf"])
        decision += sum(
            value * coefficients[char_offset + index]
            for index, value in char_features.items()
        )
        if decision >= 0:
            probability = 1.0 / (1.0 + math.exp(-decision))
        else:
            exp_value = math.exp(decision)
            probability = exp_value / (1.0 + exp_value)
        score = probability * 100.0
        reasons = ()
        if score >= DEFAULT_CONFIG.safe_max + 1:
            reasons = (
                Reason(
                    signal=SIGNAL_NAME,
                    code=REASON_CODE,
                    message=f"Text model estimates {score:.1f}% fraud risk",
                    points=score,
                ),
            )
        return SignalResult(score=score, reasons=reasons)
