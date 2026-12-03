"""Application-level assessment orchestration."""
from __future__ import annotations

from functools import lru_cache
from typing import Tuple

from . import config as cfg
from .combiner import combine
from .models import Assessment, JobPosting, Signal
from .signals.llm import LLMSignal
from .signals.company import CompanySignal
from .signals.ml_text import MLTextSignal
from .signals.rules import RulesSignal
from .signals.salary import SalarySignal


@lru_cache(maxsize=1)
def _get_signals() -> Tuple[Signal, ...]:
    signals: Tuple[Signal, ...] = (
        RulesSignal(),
        MLTextSignal(),
        CompanySignal(),
        SalarySignal.from_csv(),
    )
    if cfg.llm_signal_enabled():
        signals += (LLMSignal(),)
    return signals


def assess(posting: JobPosting) -> Assessment:
    """Run the configured signals and combine their available results."""
    results = {
        signal.name: signal.analyze(posting)
        for signal in _get_signals()
    }
    return combine(results)
