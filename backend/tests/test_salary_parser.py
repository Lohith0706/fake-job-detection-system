import pytest

from extraction.salary_parser import parse_salary
from jobguard.models import JobPosting


def p(text):
    r = parse_salary(text)
    return None if r is None else (r.salary_min, r.salary_max, r.salary_currency, r.salary_period)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Salary: ₹3.6 LPA - ₹4.5 LPA", (360000, 450000, "INR", "year")),  # Example 3
        ("Salary: ₹45,000 - ₹65,000 per month", (45000, 65000, "INR", "month")),  # Example 1
        ("earn up to ₹2,000 daily", (None, 2000, "INR", "day")),
        ("₹40k - 60k per month", (40000, 60000, "INR", "month")),
        ("Rs. 500/hour", (500, 500, "INR", "hour")),
        ("3-5 LPA", (300000, 500000, "INR", "year")),
        ("₹4.5 lakh per annum", (450000, 450000, "INR", "year")),
        ("$50,000 per year", (50000, 50000, "USD", "year")),
        ("starting at ₹30,000 monthly", (30000, None, "INR", "month")),
        ("Salary ₹45,000", (45000, 45000, "INR", None)),  # cue word, no period
        ("₹65,000 - ₹45,000 per month", (45000, 65000, "INR", "month")),  # reversed range is sorted
    ],
)
def test_parses(text, expected):
    assert p(text) == expected


def test_weekly_is_converted_to_monthly():
    lo, hi, cur, period = p("₹1,200 per week")
    assert period == "month" and lo == hi == pytest.approx(5200.0)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "Salary: Best in Industry",
        "Competitive pay and growth",
        "a registration fee of Rs 500 applies",  # amount with no period and no salary cue
        "call +91-9876543210 now",  # phone number
        "2-3 years of experience",  # no currency
        "Pune 411057",
    ],
)
def test_returns_none_when_not_a_salary(text):
    assert p(text) is None


def test_prefers_a_match_with_an_explicit_period():
    text = "Joining bonus Salary ₹5,000. Salary ₹45,000 - ₹65,000 per month"
    assert p(text) == (45000, 65000, "INR", "month")


def test_case_insensitive():
    assert p("SALARY: RS 45,000 PER MONTH") == (45000, 45000, "INR", "month")


def test_html_entity_rupee_sign():
    assert p("Salary &#8377;45,000 per month") == (45000, 45000, "INR", "month")


def test_output_feeds_jobposting():
    parsed = parse_salary("₹3.6 LPA - ₹4.5 LPA")
    posting = JobPosting(title="t", description="d", **parsed.as_posting_fields())
    assert posting.salary_max == 450000 and posting.salary_period == "year"
