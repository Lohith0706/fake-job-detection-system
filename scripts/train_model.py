"""Train, evaluate, and export JobGuard's lightweight text-risk model."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from jobguard.text_features import training_text

DEFAULT_KAGGLE_CSV = PROJECT_ROOT / "fake_job_postings.csv"
DEFAULT_INDIAN_EVAL = BACKEND_ROOT / "data" / "eval" / "indian_eval_template.csv"
DEFAULT_MODEL_OUT = BACKEND_ROOT / "data" / "ml_text_model.json"
RANDOM_STATE = 42
TEST_SIZE = 0.2
MAX_WORD_FEATURES = 50_000
MAX_CHAR_FEATURES = 50_000

_POSITIVE_LABELS = frozenset({"1", "fraud", "fraudulent", "scam", "fake"})
_NEGATIVE_LABELS = frozenset({"0", "legit", "legitimate", "safe", "real"})


def _binary_label(value: str, *, row_number: int) -> int:
    normalized = value.strip().casefold()
    if normalized in _POSITIVE_LABELS:
        return 1
    if normalized in _NEGATIVE_LABELS:
        return 0
    raise ValueError(f"unrecognized label at row {row_number}")


def load_kaggle_dataset(path: Path) -> Tuple[List[str], List[int]]:
    texts: List[str] = []
    labels: List[int] = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"title", "location", "description", "fraudulent"}
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Kaggle CSV is missing required columns: {sorted(missing)}")
        for row_number, row in enumerate(reader, start=2):
            texts.append(training_text(row))
            labels.append(_binary_label(row["fraudulent"], row_number=row_number))
    if not texts:
        raise ValueError("Kaggle CSV contains no rows")
    if set(labels) != {0, 1}:
        raise ValueError("Kaggle CSV must contain both legit and fraudulent labels")
    return texts, labels


def load_indian_eval(path: Path) -> Tuple[List[str], List[int], int]:
    """Load hand-labeled Indian rows, ignoring template/example rows."""
    texts: List[str] = []
    labels: List[int] = []
    example_rows = 0
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"title", "description", "label"}
        missing = required.difference(reader.fieldnames or ())
        if missing:
            raise ValueError(f"Indian eval CSV is missing columns: {sorted(missing)}")
        for row_number, row in enumerate(reader, start=2):
            notes = (row.get("notes") or "").casefold()
            label = (row.get("label") or "").strip()
            if "example" in notes or label.casefold() == "example":
                example_rows += 1
                continue
            if not label:
                continue
            labels.append(_binary_label(label, row_number=row_number))
            texts.append(training_text(row))
    return texts, labels, example_rows


def _make_pipeline(random_state: int = RANDOM_STATE, class_weight="balanced"):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, Pipeline

    features = FeatureUnion(
        [
            (
                "word",
                TfidfVectorizer(
                    analyzer="word",
                    ngram_range=(1, 2),
                    lowercase=True,
                    max_features=MAX_WORD_FEATURES,
                ),
            ),
            (
                "char",
                TfidfVectorizer(
                    analyzer="char",
                    ngram_range=(3, 5),
                    lowercase=True,
                    max_features=MAX_CHAR_FEATURES,
                ),
            ),
        ]
    )
    classifier = LogisticRegression(
        class_weight=class_weight,
        max_iter=1000,
        random_state=random_state,
        solver="liblinear",
    )
    return Pipeline([("features", features), ("classifier", classifier)])


def _metrics(model, texts: Sequence[str], labels: Sequence[int]) -> Dict[str, object]:
    from sklearn.metrics import (
        accuracy_score,
        average_precision_score,
        confusion_matrix,
        f1_score,
        precision_score,
        recall_score,
    )

    classifier = model.named_steps["classifier"]
    positive_index = list(classifier.classes_).index(1)
    probabilities = model.predict_proba(texts)[:, positive_index]
    predictions = (probabilities >= 0.5).astype(int)
    return {
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "pr_auc": float(average_precision_score(labels, probabilities)),
        "confusion_matrix": confusion_matrix(
            labels,
            predictions,
            labels=[0, 1],
        ).tolist(),
    }


def _report_metrics(name: str, metrics: Dict[str, object], count: int) -> None:
    print(f"{name} (n={count}):")
    for metric in ("accuracy", "precision", "recall", "f1", "pr_auc"):
        print(f"  {metric}: {metrics[metric]:.4f}")
    print(f"  confusion_matrix [legit, fraud]: {metrics['confusion_matrix']}")


def _model_document(model) -> Dict[str, object]:
    features = model.named_steps["features"]
    word_vectorizer = features.transformer_list[0][1]
    char_vectorizer = features.transformer_list[1][1]
    classifier = model.named_steps["classifier"]
    return {
        "format_version": 1,
        "feature_config": {
            "text_fields": ["title", "location", "description"],
            "word_ngram_range": [1, 2],
            "char_ngram_range": [3, 5],
            "max_word_features": MAX_WORD_FEATURES,
            "max_char_features": MAX_CHAR_FEATURES,
            "lowercase": True,
            "normalization": "l2",
        },
        "word": {
            "vocabulary": {
                term: int(index)
                for term, index in word_vectorizer.vocabulary_.items()
            },
            "idf": [float(value) for value in word_vectorizer.idf_],
        },
        "char": {
            "vocabulary": {
                term: int(index)
                for term, index in char_vectorizer.vocabulary_.items()
            },
            "idf": [float(value) for value in char_vectorizer.idf_],
        },
        "coefficients": [float(value) for value in classifier.coef_[0]],
        "intercept": float(classifier.intercept_[0]),
    }


def train_and_export(
    kaggle_csv: Path,
    indian_eval: Path,
    model_out: Path,
    test_size: float = TEST_SIZE,
    random_state: int = RANDOM_STATE,
    class_weight="balanced",
) -> None:
    from sklearn.model_selection import train_test_split

    texts, labels = load_kaggle_dataset(kaggle_csv)
    train_texts, holdout_texts, train_labels, holdout_labels = train_test_split(
        texts,
        labels,
        test_size=test_size,
        random_state=random_state,
        stratify=labels,
    )

    evaluation_model = _make_pipeline(random_state, class_weight)
    evaluation_model.fit(train_texts, train_labels)
    kaggle_metrics = _metrics(evaluation_model, holdout_texts, holdout_labels)
    _report_metrics("Kaggle stratified holdout", kaggle_metrics, len(holdout_texts))

    indian_texts, indian_labels, example_rows = load_indian_eval(indian_eval)
    if indian_labels:
        indian_metrics = _metrics(evaluation_model, indian_texts, indian_labels)
        _report_metrics("Indian hand-labeled evaluation", indian_metrics, len(indian_labels))
    else:
        print(
            "Indian evaluation: metrics unavailable "
            f"(no hand-labeled non-example rows; skipped {example_rows} example rows)."
        )

    final_model = _make_pipeline(random_state, class_weight)
    final_model.fit(texts, labels)
    model_out.parent.mkdir(parents=True, exist_ok=True)
    with model_out.open("w", encoding="utf-8", newline="\n") as file:
        json.dump(
            _model_document(final_model),
            file,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        file.write("\n")
    print(f"Exported full-Kaggle model to {model_out}")
    print(f"Classifier class_weight: {class_weight}")
    print("Training text fields: title, location, description (company_profile excluded).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kaggle-csv", type=Path, default=DEFAULT_KAGGLE_CSV)
    parser.add_argument("--indian-eval", type=Path, default=DEFAULT_INDIAN_EVAL)
    parser.add_argument("--model-out", type=Path, default=DEFAULT_MODEL_OUT)
    parser.add_argument("--test-size", type=float, default=TEST_SIZE)
    parser.add_argument("--random-state", type=int, default=RANDOM_STATE)
    parser.add_argument(
        "--class-weight",
        choices=("balanced", "none"),
        default="balanced",
        help="Use balanced classes or the dataset's natural class frequency.",
    )
    args = parser.parse_args()
    if not 0 < args.test_size < 1:
        parser.error("--test-size must be between 0 and 1")
    train_and_export(
        args.kaggle_csv,
        args.indian_eval,
        args.model_out,
        test_size=args.test_size,
        random_state=args.random_state,
        class_weight=None if args.class_weight == "none" else args.class_weight,
    )


if __name__ == "__main__":
    main()
