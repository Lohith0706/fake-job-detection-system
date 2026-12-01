import dataclasses
import math

import pytest

from jobguard.models import JobPosting, Reason, SignalResult


def test_only_title_and_description_required():
    p = JobPosting(title="Clerk", description="Do things")
    assert p.company_name is None
    assert p.contact_links == ()


def test_contact_links_coerced_to_tuple():
    p = JobPosting(title="t", description="d", contact_links=["a", "b"])
    assert p.contact_links == ("a", "b")
    assert JobPosting(title="t", description="d", contact_links="x").contact_links == ("x",)


def test_posting_is_immutable():
    p = JobPosting(title="t", description="d")
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.title = "x"  # type: ignore[misc]


def test_bad_salary_period_rejected():
    with pytest.raises(ValueError):
        JobPosting(title="t", description="d", salary_period="week")


def test_non_string_description_rejected():
    with pytest.raises(TypeError):
        JobPosting(title="t", description=None)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [-0.1, 100.1, math.nan])
def test_signal_result_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        SignalResult(score=bad)


def test_signal_result_rejects_bool_and_str():
    with pytest.raises(TypeError):
        SignalResult(score=True)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SignalResult(score="5")  # type: ignore[arg-type]


def test_signal_result_none_and_bounds_ok():
    assert SignalResult(score=None).score is None
    assert SignalResult(score=0).score == 0
    assert SignalResult(score=100).score == 100
    assert SignalResult.unavailable().score is None


def test_reasons_coerced_to_tuple():
    r = Reason("rules", "X", "msg", 5)
    assert SignalResult(score=1, reasons=[r]).reasons == (r,)
