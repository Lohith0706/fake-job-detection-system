from __future__ import annotations

import pytest

from jobguard import config
import jobguard.assess as assess_module
from jobguard.models import JobPosting, Reason, SignalResult, Verdict


class FakeSignal:
    def __init__(self, name: str, score: float) -> None:
        self.name = name
        self.score = score

    def analyze(self, posting: JobPosting) -> SignalResult:
        assert posting.title == "Engineer"
        return SignalResult(
            score=self.score,
            reasons=(
                Reason(
                    signal=self.name,
                    code=f"{self.name.upper()}_TEST",
                    message="test result",
                    points=self.score,
                ),
            ),
        )


def test_assess_runs_each_signal_and_combines_results(monkeypatch) -> None:
    monkeypatch.setattr(
        assess_module,
        "_get_signals",
        lambda: (
            FakeSignal("rules", 80.0),
            FakeSignal("ml", 60.0),
            FakeSignal("company", 20.0),
            FakeSignal("salary", 40.0),
        ),
    )

    result = assess_module.assess(
        JobPosting(title="Engineer", description="Build software")
    )

    assert result.verdict is Verdict.SUSPICIOUS
    assert result.components == {
        "rules": 80.0,
        "ml": 60.0,
        "company": 20.0,
        "salary": 40.0,
    }
    assert sum(result.weights_used.values()) == pytest.approx(1.0)


def test_assess_includes_llm_signal_only_when_enabled(monkeypatch) -> None:
    for symbol, signal_name in (
        ("RulesSignal", "rules"),
        ("MLTextSignal", "ml"),
        ("CompanySignal", "company"),
    ):
        monkeypatch.setattr(
            assess_module,
            symbol,
            lambda name=signal_name: FakeSignal(name, 0.0),
        )

    class FakeSalarySignal:
        @classmethod
        def from_csv(cls):
            return FakeSignal("salary", 0.0)

    monkeypatch.setattr(assess_module, "SalarySignal", FakeSalarySignal)
    monkeypatch.setattr(assess_module, "LLMSignal", lambda: FakeSignal("llm", 0.0))
    assess_module._get_signals.cache_clear()
    try:
        monkeypatch.setattr(config, "llm_signal_enabled", lambda: False)
        assert [signal.name for signal in assess_module._get_signals()] == [
            "rules",
            "ml",
            "company",
            "salary",
        ]

        assess_module._get_signals.cache_clear()
        monkeypatch.setattr(config, "llm_signal_enabled", lambda: True)
        assert [signal.name for signal in assess_module._get_signals()] == [
            "rules",
            "ml",
            "company",
            "salary",
            "llm",
        ]
    finally:
        assess_module._get_signals.cache_clear()
