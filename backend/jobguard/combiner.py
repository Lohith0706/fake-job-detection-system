"""Combine SignalResults into an Assessment.

Knows nothing about how signals work. Imports only models and config.
Pure and deterministic: same inputs, same output.
"""
from __future__ import annotations

import math
from typing import Dict, List, Mapping, Optional, Tuple

from .config import DEFAULT_CONFIG, Config
from .models import Assessment, Confidence, Reason, SignalResult, Verdict

NO_SIGNALS_CODE = "NO_SIGNALS"


def verdict_for(score: int, config: Config = DEFAULT_CONFIG) -> Verdict:
    """Map a rounded integer score to a verdict (spec 5 thresholds)."""
    if score <= config.safe_max:
        return Verdict.SAFE
    if score <= config.suspicious_max:
        return Verdict.SUSPICIOUS
    return Verdict.LIKELY_SCAM


def _round_half_up(x: float) -> int:
    # Python's round() is banker's rounding (34.5 -> 34); we want 34.5 -> 35.
    return int(math.floor(x + 0.5))


def _confidence(scores: List[float], config: Config) -> Confidence:
    n = len(scores)
    if n <= 1:
        return Confidence.LOW
    if n == 2:
        return Confidence.MEDIUM
    sides = {s >= config.side_split for s in scores}
    return Confidence.HIGH if len(sides) == 1 else Confidence.MEDIUM


def combine(results: Mapping[str, SignalResult], config: Config = DEFAULT_CONFIG) -> Assessment:
    """Combine named signal results into one Assessment.

    `results` maps signal name -> SignalResult. Every name must have a weight in
    config.weights (a missing weight is a configuration bug and raises ValueError).
    Signals with score None are excluded and the remaining weights renormalized;
    a missing signal never counts as safe.
    """
    unknown = [name for name in results if name not in config.weights]
    if unknown:
        raise ValueError(f"no weight configured for signal(s): {sorted(unknown)}")

    components: Dict[str, Optional[float]] = {name: r.score for name, r in results.items()}
    available = {name: r for name, r in results.items() if r.score is not None}

    if not available:
        score = config.no_signal_score
        return Assessment(
            risk_score=score,
            verdict=verdict_for(score, config),
            confidence=Confidence.LOW,
            reasons=(
                Reason(
                    signal="combiner",
                    code=NO_SIGNALS_CODE,
                    message="No checks could be completed, so this posting could not be assessed.",
                    points=0.0,
                ),
            ),
            components=components,
            weights_used={},
        )

    total_weight = sum(config.weights[name] for name in available)
    weights_used = {
        name: round(config.weights[name] / total_weight, 12)
        for name in available
    }
    final = sum(weights_used[name] * available[name].score for name in available)  # type: ignore[operator]

    # Adjustment 1: hard floor.
    matched_codes = {reason.code for r in available.values() for reason in r.reasons}
    if matched_codes.intersection(config.floor_codes):
        final = max(final, config.floor_score)

    # Adjustment 2: agreement bonus.
    high = sum(1 for r in available.values() if r.score >= config.agreement_threshold)  # type: ignore[operator]
    if high >= config.agreement_min_signals:
        final = min(100.0, final + config.agreement_bonus)

    # Adjustment 3: round and clamp.
    risk_score = max(0, min(100, _round_half_up(final)))

    # Reasons: rank by points x base signal weight, highest first (decision P7).
    ranked: List[Tuple[float, str, str, Reason]] = []
    for name, r in results.items():
        for reason in r.reasons:
            if r.score is None and reason.points != 0:
                continue
            impact = reason.points * config.weights[name]
            ranked.append((impact, name, reason.code, reason))
    ranked.sort(key=lambda t: (-t[0], t[1], t[2]))
    top_reasons = tuple(t[3] for t in ranked[: config.max_reasons])

    confidence = _confidence([r.score for r in available.values()], config)  # type: ignore[misc]
    if confidence == Confidence.HIGH and (("company" in components and components["company"] is None) or any(
        reason.code in {"WEBSITE_UNREACHABLE", "NO_WEBSITE_OR_UNREACHABLE"} for _, _, _, reason in ranked
    )):
        confidence = Confidence.MEDIUM

    return Assessment(
        risk_score=risk_score,
        verdict=verdict_for(risk_score, config),
        confidence=confidence,
        reasons=top_reasons,
        components=components,
        weights_used=weights_used,
    )
