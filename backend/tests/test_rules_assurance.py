"""Regression tests: employer assurances ("does not require candidates to pay ...") must not fire
fee / sensitive-data / chat rules, while real demands still do. Also covers the evidence snippet.

Origin: a real Microsoft posting scored LIKELY_SCAM because the sentence
"Microsoft does not require candidates to pay recruitment or job registration fees."
put 7 words between "not" and the fee phrase, beyond the old 6-word negation reach."""
import pytest

from jobguard.combiner import combine
from jobguard.models import JobPosting, SignalResult, Verdict
from jobguard.signals.rules import RulesSignal

SIGNAL = RulesSignal()
GOOD = (
    "You will design, build and maintain backend services for our payments platform. "
    "Responsibilities include writing clean code, reviewing pull requests and working with "
    "product managers on planning. Candidates need a degree in computer science and three "
    "years of experience with Python."
)


def post(extra: str, **kw) -> JobPosting:
    base = dict(title="Software Engineer 2", description=GOOD + " " + extra, company_name="Microsoft")
    base.update(kw)
    return JobPosting(**base)


def codes(p):
    return {r.code for r in SIGNAL.analyze(p).reasons}


MICROSOFT = "Microsoft does not require candidates to pay recruitment or job registration fees."


def test_real_microsoft_sentence_does_not_fire_the_fee_rule():
    assert "UPFRONT_FEE" not in codes(post(MICROSOFT))


def test_real_microsoft_posting_is_safe_end_to_end():
    # numbers from the live run: ML 24, company 0
    rules = SIGNAL.analyze(post(MICROSOFT))
    out = combine({"rules": rules, "ml": SignalResult(24.0), "company": SignalResult(0.0)})
    assert out.verdict == Verdict.SAFE


@pytest.mark.parametrize(
    "text",
    [
        MICROSOFT,
        "Microsoft will never ask candidates to pay recruitment or job registration fees.",
        "The company doesn't require applicants to pay any kind of registration fee at any stage.",
        "We do not ask candidates for any security deposit or training fee during hiring.",
        "Candidates will not be asked to pay a registration fee.",
        "Applicants are not required to pay any joining fee.",
        "Recruiters will never collect an application fee from you.",
    ],
)
def test_assurances_do_not_fire_upfront_fee(text):
    assert "UPFRONT_FEE" not in codes(post(text))


@pytest.mark.parametrize(
    "text",
    [
        "Microsoft will never ask you to share your OTP or bank details with anyone.",
        "We do not request Aadhaar or PAN card details at any stage of the process.",
    ],
)
def test_assurances_do_not_fire_sensitive_data(text):
    assert "SENSITIVE_DATA_REQUEST" not in codes(post(text))


def test_assurance_does_not_fire_chat_rule():
    assert "OFF_PLATFORM_CHAT" not in codes(post("We will never contact you on WhatsApp or Telegram."))


@pytest.mark.parametrize(
    "text",
    [
        "We do not ask for experience but you must pay a registration fee of Rs 500.",
        "Do not hesitate to ask us how to pay the registration fee of Rs 500.",
        "We do not charge interview fees and require a registration fee of Rs 500.",
        "Do not delay, pay the registration fee today.",
        "We never charge any fees. A registration fee of Rs 500 is required to start.",
        "No experience required, registration fee of Rs 500 applies.",
    ],
)
def test_real_demands_still_fire_upfront_fee(text):
    assert "UPFRONT_FEE" in codes(post(text))


def test_real_sensitive_demand_still_fires_after_an_assurance_about_something_else():
    assert "SENSITIVE_DATA_REQUEST" in codes(
        post("We do not provide laptops, but send your Aadhaar and bank details on WhatsApp.")
    )


# ---- evidence snippet ---------------------------------------------------------------

def test_upfront_fee_reason_carries_the_matched_phrase():
    res = SIGNAL.analyze(post("Candidates must pay a registration fee of Rs 500 to confirm their seat."))
    fee = next(r for r in res.reasons if r.code == "UPFRONT_FEE")
    assert "registration fee" in fee.evidence
    assert 0 < len(fee.evidence) <= 120
    assert "  " not in fee.evidence and "\n" not in fee.evidence


def test_other_rules_have_empty_evidence():
    res = SIGNAL.analyze(post("Apply immediately! Contact us on WhatsApp. Registration fee Rs 500."))
    others = [r for r in res.reasons if r.code != "UPFRONT_FEE"]
    assert others  # urgency and chat fired
    assert all(r.evidence == "" for r in others)
