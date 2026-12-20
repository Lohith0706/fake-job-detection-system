from checks.hf_check import check_local_ml


def test_local_ml_check_uses_the_offline_model_result() -> None:
    result = check_local_ml({"probability": 82.0, "top_terms": ["telegram"]})

    assert result["name"] == "Local ML Classifier"
    assert result["status"] == "fail"
    assert "82% fraud risk" in result["detail"]


def test_local_ml_check_is_unknown_if_the_model_is_missing() -> None:
    result = check_local_ml(None)

    assert result["status"] == "unknown"
    assert "not available" in result["detail"]
