import dataclasses

import pytest

from jobguard.combiner import NO_SIGNALS_CODE, combine, verdict_for
from jobguard.config import DEFAULT_CONFIG, Config
from jobguard.models import Confidence, Reason, SignalResult, Verdict


def sr(score, *codes, signal="rules", points=10.0):
    return SignalResult(
        score=score,
        reasons=tuple(Reason(signal, c, f"{c} message", points) for c in codes),
    )


# ---- verdict thresholds (34/35 and 64/65) ---------------------------------

@pytest.mark.parametrize(
    "score,expected",
    [
        (0, Verdict.SAFE),
        (34, Verdict.SAFE),
        (35, Verdict.SUSPICIOUS),
        (64, Verdict.SUSPICIOUS),
        (65, Verdict.LIKELY_SCAM),
        (100, Verdict.LIKELY_SCAM),
    ],
)
def test_verdict_boundaries(score, expected):
    assert verdict_for(score) == expected


@pytest.mark.parametrize(
    "raw,score,verdict",
    [
        (34.4, 34, Verdict.SAFE),
        (34.5, 35, Verdict.SUSPICIOUS),  # half rounds up, not banker's
        (64.4, 64, Verdict.SUSPICIOUS),
        (64.5, 65, Verdict.LIKELY_SCAM),
    ],
)
def test_boundaries_through_combine(raw, score, verdict):
    a = combine({"rules": sr(raw)})
    assert (a.risk_score, a.verdict) == (score, verdict)


# ---- weight renormalization -----------------------------------------------

def test_weights_renormalized_over_available():
    a = combine({"rules": sr(80), "ml": sr(20), "company": sr(None), "salary": sr(None)})
    # (0.35*80 + 0.30*20) / 0.65 = 52.3
    assert a.risk_score == 52
    assert a.weights_used == pytest.approx({"rules": 0.35 / 0.65, "ml": 0.30 / 0.65})
    assert sum(a.weights_used.values()) == pytest.approx(1.0)


def test_missing_signal_is_not_treated_as_safe():
    with_zero = combine({"rules": sr(60), "company": sr(0)})
    with_none = combine({"rules": sr(60), "company": sr(None)})
    assert with_none.risk_score == 60
    assert with_zero.risk_score < with_none.risk_score


def test_all_four_signals_use_spec_weights():
    a = combine({"rules": sr(100), "ml": sr(0), "company": sr(0), "salary": sr(0)})
    assert a.risk_score == 35
    assert a.weights_used == pytest.approx({"rules": 0.35, "ml": 0.30, "company": 0.25, "salary": 0.10})


def test_components_include_unavailable_signals_as_none():
    a = combine({"rules": sr(10), "company": sr(None)})
    assert a.components == {"rules": 10, "company": None}


def test_unknown_signal_name_raises():
    with pytest.raises(ValueError, match="mystery"):
        combine({"mystery": sr(10)})


def test_optional_llm_signal_has_low_weight():
    a = combine({"rules": sr(0), "llm": sr(100)})
    # llm share = 0.05 / (0.35 + 0.05) = 12.5% of 100 -> 12.5, rounded half up
    assert a.risk_score == 13
    assert a.weights_used["llm"] < a.weights_used["rules"]


# ---- hard floor -----------------------------------------------------------

@pytest.mark.parametrize("code", ["UPFRONT_FEE", "SENSITIVE_DATA_REQUEST"])
def test_floor_applies(code):
    a = combine({"rules": sr(40, code), "ml": sr(0)})
    # raw = (0.35*40 + 0) / 0.65 = 21.5 -> floored to 70
    assert a.risk_score == 70
    assert a.verdict == Verdict.LIKELY_SCAM


def test_floor_does_not_lower_a_higher_score():
    a = combine({"rules": sr(95, "UPFRONT_FEE")})
    assert a.risk_score == 95  # only one signal, so no agreement bonus either


def test_floor_not_triggered_by_other_codes():
    a = combine({"rules": sr(20, "URGENCY_LANGUAGE")})
    assert a.risk_score == 20


def test_floor_comes_before_agreement_bonus():
    # floor lifts rules-only 40 -> 70; one signal >= 70 so no bonus
    a = combine({"rules": sr(40, "UPFRONT_FEE")})
    assert a.risk_score == 70
    # two signals >= 70 after the floor: bonus applies on top of the floored value
    b = combine({"rules": sr(70, "UPFRONT_FEE"), "ml": sr(70)})
    assert b.risk_score == 80


# ---- agreement bonus ------------------------------------------------------

def test_agreement_bonus_two_signals_at_70():
    a = combine({"rules": sr(70), "ml": sr(70), "company": sr(0)})
    # (24.5 + 21 + 0) / 0.90 = 50.55 -> +10 = 60.55 -> 61
    assert a.risk_score == 61


def test_no_bonus_with_single_high_signal():
    a = combine({"rules": sr(90), "ml": sr(10)})
    assert a.risk_score == round((0.35 * 90 + 0.30 * 10) / 0.65)


def test_agreement_threshold_is_inclusive():
    assert combine({"rules": sr(70), "ml": sr(70)}).risk_score == 80
    assert combine({"rules": sr(69.9), "ml": sr(70)}).risk_score < 80


def test_bonus_capped_at_100():
    assert combine({"rules": sr(100), "ml": sr(100)}).risk_score == 100
    assert combine({"rules": sr(95), "ml": sr(95)}).risk_score == 100


# ---- confidence -----------------------------------------------------------

def test_confidence_low_with_one_signal():
    assert combine({"rules": sr(50), "ml": sr(None)}).confidence == Confidence.LOW


def test_confidence_medium_with_two_signals():
    assert combine({"rules": sr(10), "ml": sr(12)}).confidence == Confidence.MEDIUM


def test_confidence_high_three_agree_low_side():
    a = combine({"rules": sr(10), "ml": sr(20), "company": sr(49.9)})
    assert a.confidence == Confidence.HIGH


def test_confidence_high_three_agree_high_side_inclusive_50():
    a = combine({"rules": sr(50), "ml": sr(80), "company": sr(60)})
    assert a.confidence == Confidence.HIGH


def test_confidence_medium_three_disagree():
    a = combine({"rules": sr(10), "ml": sr(90), "company": sr(20)})
    assert a.confidence == Confidence.MEDIUM


# ---- no signals -----------------------------------------------------------

def test_no_signals_is_not_safe():
    a = combine({"rules": sr(None), "ml": sr(None)})
    assert a.verdict == Verdict.SUSPICIOUS
    assert a.confidence == Confidence.LOW
    assert a.reasons[0].code == NO_SIGNALS_CODE
    assert a.weights_used == {}


def test_empty_results_does_not_crash():
    assert combine({}).verdict == Verdict.SUSPICIOUS


# ---- reasons --------------------------------------------------------------

def test_reasons_sorted_by_points_times_weight_and_capped():
    results = {
        "rules": sr(50, *[f"R{i}" for i in range(8)], signal="rules", points=10.0),
        "company": sr(50, "BIG", signal="company", points=35.0),
    }
    a = combine(results)
    assert len(a.reasons) == 6
    # company BIG: 35*0.25=8.75 ; rules each: 10*0.35=3.5
    assert a.reasons[0].code == "BIG"
    assert [r.code for r in a.reasons[1:]] == ["R0", "R1", "R2", "R3", "R4"]  # stable tie order


def test_reasons_from_unavailable_signals_are_ignored():
    unavailable = SignalResult(score=None, reasons=(Reason("company", "X", "m", 99),))
    a = combine({"rules": sr(10, "A"), "company": unavailable})
    assert [r.code for r in a.reasons] == ["A"]


def test_combine_is_deterministic_and_does_not_mutate():
    results = {"rules": sr(40, "UPFRONT_FEE"), "ml": sr(30)}
    assert combine(results) == combine(results)
    assert results["rules"].score == 40


# ---- config validation ----------------------------------------------------

def test_config_rejects_bad_thresholds():
    with pytest.raises(ValueError):
        Config(safe_max=70, suspicious_max=60)


def test_config_rejects_nonpositive_weight():
    with pytest.raises(ValueError):
        Config(weights={"rules": 0.0})


def test_custom_config_changes_verdict():
    cfg = dataclasses.replace(DEFAULT_CONFIG, safe_max=10)
    assert verdict_for(20, cfg) == Verdict.SUSPICIOUS
    assert verdict_for(20) == Verdict.SAFE


def test_unreachable_site_retains_uncertainty_without_adding_risk():
    assessment = combine({
        "rules": sr(0),
        "ml": sr(5),
        "salary": sr(0),
        "company": sr(None, "WEBSITE_UNREACHABLE", signal="company", points=0),
    })
    assert assessment.confidence == Confidence.MEDIUM
    assert "company" not in assessment.weights_used
    assert any(r.code == "WEBSITE_UNREACHABLE" for r in assessment.reasons)
