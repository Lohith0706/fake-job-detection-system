from pathlib import Path

import pytest

from jobguard.combiner import combine
from jobguard.models import JobPosting, SignalResult, Verdict
from jobguard.signals.rules import RulesSignal
from jobguard.signals.salary import (
    DEFAULT_REFERENCE_PATH,
    SalaryReference,
    SalarySignal,
    load_reference,
    score_for_ratio,
)

# Synthetic reference with round numbers so ratios are exact.
REF = [
    SalaryReference("data entry", "entry", 10000, ("data entry", "typist")),
    SalaryReference("data entry", "mid", 20000, ("data entry", "typist")),
    SalaryReference("data entry", "senior", 30000, ("data entry", "typist")),
    SalaryReference("software engineer", "entry", 30000, ("software engineer", "developer")),
    SalaryReference("software engineer", "mid", 60000, ("software engineer", "developer")),
    SalaryReference("only mid", "mid", 40000, ("analyst",)),
    SalaryReference("senior developer", "senior", 99000, ("senior developer",)),
]
SIG = SalarySignal(REF)


def job(title="Data Entry Operator", desc="Enter records into our system.", **kw):
    base = dict(salary_period="month", salary_max=10000)
    base.update(kw)
    return JobPosting(title=title, description=desc, **base)


def score(p):
    return SIG.analyze(p).score


# ---- ratio bands (spec 4.4) ---------------------------------------------------------

@pytest.mark.parametrize(
    "ratio,expected",
    [(0.5, 0), (1.0, 0), (1.5, 0), (1.5001, 40), (2.5, 40), (2.5001, 70), (4.0, 70), (4.0001, 100), (10, 100)],
)
def test_score_for_ratio_bands(ratio, expected):
    assert score_for_ratio(ratio) == expected


@pytest.mark.parametrize(
    "offered,expected",
    [(15000, 0), (15001, 40), (25000, 40), (25001, 70), (40000, 70), (40001, 100)],
)
def test_bands_through_the_signal(offered, expected):
    # no experience -> entry median 10,000
    p = job(desc="No experience required.", salary_max=offered)
    assert score(p) == expected


def test_spec_case_2_within_1_2x_is_zero_with_no_reasons():
    res = SIG.analyze(job(desc="Responsibilities include entry. No experience required.", salary_max=12000))
    assert res.score == 0 and res.reasons == ()


def test_spec_case_3_three_times_median_scores_70():
    res = SIG.analyze(job(desc="No experience required.", salary_max=30000))
    assert res.score == 70
    assert res.reasons[0].code == "SALARY_ABOVE_MARKET" and res.reasons[0].points == 70
    assert "3.0x" in res.reasons[0].message and "data entry" in res.reasons[0].message


# ---- null cases (never an exception, never "safe") -------------------------------------

@pytest.mark.parametrize(
    "p",
    [
        job(salary_max=None, salary_min=None),
        job(salary_period=None),
        job(salary_currency="USD"),
        job(salary_max=0),
        job(salary_max=-5),
        job(salary_max=float("nan")),
        job(salary_max=float("inf")),
        job(title="Astronaut"),
        job(title=""),
    ],
)
def test_unavailable_returns_none(p):
    res = SIG.analyze(p)
    assert res == SignalResult(score=None)


def test_empty_reference_always_unavailable():
    assert SalarySignal([]).analyze(job()).score is None
    assert SalarySignal().analyze(job()).score is None


# ---- period and currency normalization --------------------------------------------------

@pytest.mark.parametrize(
    "period,amount,expected_monthly",
    [("month", 10000, 10000), ("year", 120000, 10000), ("hour", 62.5, 10000), ("day", 10000 / 26, 10000)],
)
def test_period_conversion(period, amount, expected_monthly):
    # all four land exactly on the entry median (ratio 1.0 -> score 0), and 2x of it scores 40
    assert score(job(desc="No experience.", salary_period=period, salary_max=amount)) == 0
    assert score(job(desc="No experience.", salary_period=period, salary_max=amount * 2)) == 40


def test_explicit_inr_currency_is_accepted():
    assert score(job(desc="No experience.", salary_currency="INR", salary_max=30000)) == 70
    assert score(job(desc="No experience.", salary_currency="inr", salary_max=30000)) == 70


def test_min_only_salary_is_used():
    assert score(job(desc="No experience.", salary_min=30000, salary_max=None)) == 70


def test_max_is_preferred_over_min():
    assert score(job(desc="No experience.", salary_min=10000, salary_max=30000)) == 70


# ---- experience level (gap G8) ------------------------------------------------------------

def test_no_experience_uses_entry_even_for_a_senior_title():
    p = job(title="Senior Data Entry Operator", desc="No experience needed.", salary_max=20000)
    assert score(p) == 40  # entry median 10,000 -> 20,000 is 2.0x; the senior median (30,000) would give 0


def test_senior_title_uses_senior_median():
    p = job(title="Senior Data Entry Lead", desc="Manage the team.", salary_max=30000)
    assert score(p) == 0  # senior median 30,000 -> 1.0x


def test_junior_title_uses_entry_median():
    assert score(job(title="Junior Typist", desc="Type documents.", salary_max=30000)) == 70


@pytest.mark.parametrize("years,median", [(1, 10000), (2, 10000), (3, 20000), (6, 20000), (7, 30000), (10, 30000)])
def test_years_of_experience_pick_the_level(years, median):
    p = job(desc=f"Requires {years} years of experience in records.", salary_max=median)
    assert score(p) == 0
    assert score(job(desc=f"Requires {years} years of experience in records.", salary_max=median * 3)) == 70


def test_unknown_level_uses_the_highest_median():
    # no hint: compared with the senior median (30,000) so a real employer is not accused
    assert score(job(desc="Enter records.", salary_max=30000)) == 0
    assert score(job(desc="Enter records.", salary_max=60000)) == 40


def test_level_missing_for_the_role_gives_none():
    # "only mid" has no entry row, and "no experience" asks for entry
    p = job(title="Analyst", desc="No experience required.", salary_max=40000)
    assert score(p) is None
    assert score(job(title="Analyst", desc="Analyse data.", salary_max=40000)) == 0  # unknown level -> max median


# ---- role matching -----------------------------------------------------------------------------

def test_matching_is_case_insensitive_and_allows_plurals():
    assert score(job(title="DATA ENTRY OPERATOR")) is not None
    assert score(job(title="Typists wanted")) is not None
    assert score(job(title="Software Engineers")) is not None


def test_longest_keyword_wins():
    # "senior developer" (16 chars) beats "developer"; only the senior row exists for it
    p = job(title="Senior Developer", desc="Build things.", salary_max=99000)
    assert score(p) == 0


def test_keyword_must_be_a_whole_word():
    assert score(job(title="Datatyping Expert")) is None


def test_role_is_matched_on_title_only():
    assert score(job(title="Executive", desc="data entry typist developer")) is None


# ---- loading the reference CSV --------------------------------------------------------------------

def write(tmp_path, body):
    f = tmp_path / "ref.csv"
    f.write_text(body, encoding="utf-8")
    return f


HEADER = "category,experience_level,median_monthly,keywords\n"


def test_loader_skips_comments_and_blank_lines(tmp_path):
    f = write(tmp_path, "# comment\n\n" + HEADER + "\n# another\ndata entry,entry,10000,data entry|typist\n")
    rows = load_reference(f)
    assert rows == [SalaryReference("data entry", "entry", 10000.0, ("data entry", "typist"))]


def test_loader_missing_file_gives_empty(tmp_path):
    assert load_reference(tmp_path / "nope.csv") == []
    assert SalarySignal.from_csv(tmp_path / "nope.csv").analyze(job()).score is None


@pytest.mark.parametrize(
    "row",
    [
        "x,expert,100,x",  # bad level
        "x,entry,abc,x",  # bad number
        "x,entry,-5,x",  # non-positive
        "x,entry,100,",  # no keywords
        ",entry,100,x",  # no category
    ],
)
def test_loader_rejects_bad_rows(tmp_path, row):
    with pytest.raises(ValueError):
        load_reference(write(tmp_path, HEADER + row + "\n"))


def test_loader_rejects_duplicates_and_missing_columns(tmp_path):
    with pytest.raises(ValueError, match="duplicate"):
        load_reference(write(tmp_path, HEADER + "x,entry,1,x\nx,entry,2,x\n"))
    with pytest.raises(ValueError):
        load_reference(write(tmp_path, "category,median_monthly\nx,1\n"))


# ---- the shipped placeholder file -----------------------------------------------------------------------

def test_placeholder_file_is_loadable_and_clearly_marked():
    text = Path(DEFAULT_REFERENCE_PATH).read_text(encoding="utf-8")
    assert "PLACEHOLDER" in text and "NOT REAL" in text
    rows = load_reference(DEFAULT_REFERENCE_PATH)
    assert len(rows) >= 9
    assert {r.level for r in rows} == {"entry", "mid", "senior"}


def test_placeholder_file_unknown_role_is_null_and_known_role_scores():
    sig = SalarySignal.from_csv()
    assert sig.analyze(job(title="Astronaut")).score is None
    scam = job(title="Data Entry Operator", desc="No experience required.", salary_max=60000)
    assert sig.analyze(scam).score == 100  # spec case 1 pay: Rs 60,000/month for entry data entry


# ---- integration with the combiner -------------------------------------------------------------------------

def test_salary_reason_reaches_the_combined_assessment():
    p = job(title="Data Entry Operator", desc="No experience required.", salary_max=30000,
            company_name="Acme Pvt Ltd")
    out = combine({"rules": RulesSignal().analyze(p), "salary": SIG.analyze(p)})
    assert out.components["salary"] == 70
    assert "SALARY_ABOVE_MARKET" in {r.code for r in out.reasons}
    # Salary weighs 0.10, so with only a vague-duties rule (10) alongside it the blend is
    # still SAFE (about 23). Spec case 3 reaches SUSPICIOUS only with the company signal.
    assert out.verdict == Verdict.SAFE
