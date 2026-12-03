from __future__ import annotations

import json
from pathlib import Path


def test_vercel_includes_runtime_salary_data_and_ml_model() -> None:
    project_root = Path(__file__).resolve().parents[2]
    config = json.loads((project_root / "vercel.json").read_text(encoding="utf-8"))
    include_files = config["functions"]["api/index.py"]["includeFiles"]
    included = [include_files] if isinstance(include_files, str) else include_files

    assert "backend/data/salary_reference.csv" in included
    assert "backend/data/ml_text_model.json" in included
