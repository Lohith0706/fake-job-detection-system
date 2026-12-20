"""Tests for the rules signal. Written against the spec table (4.1), the three
postings in example_job_postings.md, and real phrases from the Kaggle sample."""
import re
import time
from pathlib import Path

import pytest

from jobguard import config
from jobguard.combiner import combine
from jobguard.models import Confidence, JobPosting, Verdict
from jobguard.signals.rules import IMPLEMENTED_CODES, RulesSignal

SIGNAL = RulesSignal()

# A clean baseline: no rule should fire on this posting.
GOOD_DESC = (
    "You will design, build and maintain backend services for our payments platform. "
    "Responsibilities include writing clean code, reviewing pull requests and working with "
    "product managers on planning. Candidates need a degree in computer science and three "
    "years of experience with Python. We offer health insurance and a learning budget."
)


def posting(**kw) -> JobPosting:
    base = dict(
        title="Backend Engineer",
        description=GOOD_DESC,
        company_name="Acme Systems Pvt Ltd",
        company_website="https://www.acme-systems.com",
        contact_email="careers@acme-systems.com",
    )
    base.update(kw)
    return JobPosting(**base)


def desc_posting(extra: str, **kw) -> JobPosting:
    return posting(description=GOOD_DESC + " " + extra, **kw)


def codes(p: JobPosting) -> set:
    return {r.code for r in SIGNAL.analyze(p).reasons}


# ---- baseline and structure -------------------------------------------------

def test_clean_baseline_fires_nothing():
    res = SIGNAL.analyze(posting())
    assert res.score == 0
    assert res.reasons == ()


def test_every_configured_rule_is_implemented_and_vice_versa():
    assert IMPLEMENTED_CODES == set(config.RULE_POINTS)


def test_reason_fields_and_points_come_from_config():
    res = SIGNAL.analyze(desc_posting("Pay a registration fee of Rs 500."))
    fee = next(r for r in res.reasons if r.code == "UPFRONT_FEE")
    assert fee.signal == "rules"
    assert fee.points == config.RULE_POINTS["UPFRONT_FEE"] == 40
    assert fee.message
    assert len({r.code for r in res.reasons}) == len(res.reasons)


def test_upfront_fee_evidence_is_limited_to_that_rule():
    res = SIGNAL.analyze(
        desc_posting("Pay a registration fee of Rs 500. Contact us on Telegram.")
    )
    fee = next(r for r in res.reasons if r.code == "UPFRONT_FEE")
    other = next(r for r in res.reasons if r.code == "OFF_PLATFORM_CHAT")

    assert fee.evidence
    assert "registration fee" in fee.evidence.lower()
    assert other.evidence == ""


def test_matching_is_case_insensitive():
    assert "UPFRONT_FEE" in codes(desc_posting("PAY A REGISTRATION FEE TODAY"))


def test_score_capped_at_100():
    p = desc_posting(
        "Registration fee Rs 500. Send Aadhaar to WhatsApp. 100% placement guarantee. "
        "Apply immediately. Direct joining.",
        contact_email="x@gmail.com",
    )
    assert SIGNAL.analyze(p).score == 100


# ---- UPFRONT_FEE: positives (spec wording) -----------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Pay a registration fee of Rs 500 to confirm your seat.",
        "A security deposit of Rs 2,000 is required.",
        "Training fee of Rs 3000 applies.",
        "Kit charges Rs 1,200 payable on joining day.",
        "You must pay to apply for this role.",
        "Pay Rs 500 registration fee to activate your ID.",
        "Refundable registration fee of ₹1,499 must be paid via Google Pay.",
        "Please transfer Rs 999 to confirm.",
        "Processing fees apply for every applicant.",
        "Advance fee needed.",
    ],
)
def test_upfront_fee_positive(text):
    assert "UPFRONT_FEE" in codes(desc_posting(text))


# ---- UPFRONT_FEE: negation guards ---------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "No registration fee.",
        "We do not charge any registration fee from candidates.",
        "We don\u2019t charge any registration fee.",  # curly apostrophe
        "We never take any security deposit.",
        "There is no registration, training or security fee.",
        "No upfront fees.",
        "Registration fee: nil.",
        "Registration fee is not required.",
        "Application fee is waived for all candidates.",
        "We do not charge any fees for recruitment.",  # Infosys wording, bare "fees"
        "No experience required - No dialogue - No upfront fees",  # real Kaggle (legit)
    ],
)
def test_upfront_fee_negated_does_not_fire(text):
    assert "UPFRONT_FEE" not in codes(desc_posting(text))


def test_accounting_terms_are_not_fees():
    # real Kaggle row: "monitor guest ledger, advance deposit ledger ..." (hotel accounting duties)
    p = desc_posting("Monitor guest ledger, advance deposit ledger and related ledgers for accuracy.")
    assert "UPFRONT_FEE" not in codes(p)
    assert "UPFRONT_FEE" in codes(desc_posting("An advance deposit of Rs 1,000 is required."))


def test_no_desk_fees_workplace_perk_does_not_fire():
    # Real Kaggle legit phrasing: "Warm Environment No Desk Fees" (a perk, not a candidate fee)
    p = desc_posting("Perks: Office Support Warm Environment No Desk Fees In-House Marketing Department")
    assert "UPFRONT_FEE" not in codes(p)


def test_no_desk_fees_alone_does_not_fire_even_without_negation_word():
    assert "UPFRONT_FEE" not in codes(desc_posting("Desk fees are covered by the company."))


def test_reassurance_phrases_alone_do_not_fire():
    # Real Kaggle scam phrasing: scammers also say this, so the fee rule must not
    # fire on it; other signals have to catch these postings.
    for text in (
        "No Experience Required And Never Any Fees.Work Anytime 1 To 2 Hrs Daily",
        "(NO START UP FEES. NO MONEY IS REQUIRED.)",
    ):
        assert "UPFRONT_FEE" not in codes(desc_posting(text))


# ---- UPFRONT_FEE: negation must not hide a real fee ---------------------------

@pytest.mark.parametrize(
    "text",
    [
        # separate sentences
        "We never charge any fees. A registration fee of Rs 500 is required to start.",
        "Never Any Fees.\nRegistration fee Rs 500 payable today.",
        # same sentence, clause break
        "We never charge any fees, but a registration fee of Rs 500 is required.",
        "No experience required, registration fee of Rs 500 applies.",
        # negation word elsewhere, comma-separated unrelated clause
        "No experience needed, training fee Rs 2000 to be paid.",
    ],
)
def test_negation_does_not_hide_a_real_fee(text):
    assert "UPFRONT_FEE" in codes(desc_posting(text))


def test_never_any_fees_plus_registration_fee_still_triggers_the_floor():
    p = desc_posting("We never charge any fees. Registration fee of Rs 500 is required to start.")
    rules = SIGNAL.analyze(p)
    assert "UPFRONT_FEE" in {r.code for r in rules.reasons}
    # even with a low rules score and a clean ML signal, the combiner floors at 70
    out = combine({"rules": rules, "ml": type(rules)(score=0.0)})
    assert out.risk_score >= 70
    assert out.verdict == Verdict.LIKELY_SCAM


def test_never_any_fees_alone_does_not_reach_the_floor():
    rules = SIGNAL.analyze(desc_posting("We never charge any fees."))
    out = combine({"rules": rules})
    assert out.risk_score < 70
    assert "UPFRONT_FEE" not in {r.code for r in out.reasons}


# ---- OFF_PLATFORM_CHAT ----------------------------------------------------------

@pytest.mark.parametrize(
    "text", ["Contact us on Telegram.", "Message our HR on WhatsApp: +91 90000 00000", "Join t.me/jobsnow"]
)
def test_off_platform_chat_positive(text):
    assert "OFF_PLATFORM_CHAT" in codes(desc_posting(text))


def test_off_platform_chat_from_contact_links():
    assert "OFF_PLATFORM_CHAT" in codes(posting(contact_links=("https://wa.me/910000000000",)))


def test_off_platform_chat_negated_or_absent():
    assert "OFF_PLATFORM_CHAT" not in codes(desc_posting("Do not contact us on WhatsApp."))
    assert "OFF_PLATFORM_CHAT" not in codes(posting())


# ---- FREE_EMAIL_DOMAIN / EMAIL_DOMAIN_MISMATCH ---------------------------------------

def test_free_email_with_company_fires():
    assert "FREE_EMAIL_DOMAIN" in codes(posting(contact_email="hr.acme@gmail.com"))


def test_free_email_found_only_in_description_fires():
    p = posting(contact_email=None, description=GOOD_DESC + " Write to acme.jobs@yahoo.com today.")
    assert "FREE_EMAIL_DOMAIN" in codes(p)


def test_corporate_email_does_not_fire_free_email():
    assert "FREE_EMAIL_DOMAIN" not in codes(posting())


def test_free_email_without_any_company_claim_does_not_fire():
    p = JobPosting(title="Need a tutor", description=GOOD_DESC, contact_email="parent@gmail.com")
    c = codes(p)
    assert "FREE_EMAIL_DOMAIN" not in c
    assert "MISSING_COMPANY" in c


@pytest.mark.parametrize(
    "email,site,fires",
    [
        ("hr@acme.com", "https://www.acme.com", False),
        ("careers@mail.acme.co.in", "https://acme.co.in", False),
        ("hr@other.com", "https://acme.com", True),
        ("hr@other.co.in", "www.acme.co.in", True),
        ("hr@acme.com", None, False),  # no website: nothing to compare
        ("hr@acme.com", "acme.com", False),  # bare domain
    ],
)
def test_email_domain_mismatch(email, site, fires):
    p = posting(contact_email=email, company_website=site)
    assert ("EMAIL_DOMAIN_MISMATCH" in codes(p)) is fires


def test_free_email_plus_company_website_counts_both_rules():
    c = codes(posting(contact_email="hr@gmail.com", company_website="https://acme.com"))
    assert {"FREE_EMAIL_DOMAIN", "EMAIL_DOMAIN_MISMATCH"} <= c


def test_mismatch_not_fired_when_any_email_matches_site():
    p = posting(
        contact_email="hr@acme-systems.com",
        description=GOOD_DESC + " Backup: someone@other.com",
    )
    assert "EMAIL_DOMAIN_MISMATCH" not in codes(p)


# ---- URGENCY_LANGUAGE -----------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    ["Apply immediately!", "Only limited seats left.", "Urgent joining required.", "Offer valid today only.",
     "We have an urgent hiring need.", "We are urgently hiring analysts."],
)
def test_urgency_positive(text):
    assert "URGENCY_LANGUAGE" in codes(desc_posting(text))


@pytest.mark.parametrize("text", ["Click apply now to submit.", "Immediate joiners preferred."])
def test_urgency_negative(text):
    assert "URGENCY_LANGUAGE" not in codes(desc_posting(text))


def test_urgency_is_flat_not_per_occurrence():
    res = SIGNAL.analyze(desc_posting("Apply immediately. Limited seats. Today only."))
    assert [r.code for r in res.reasons].count("URGENCY_LANGUAGE") == 1
    assert res.score == 10


# ---- spec case 7 (rules + combiner part) ------------------------------------------------

def test_single_urgent_hiring_mention_stays_safe():
    p = desc_posting("We are doing urgent hiring for this team.")
    res = SIGNAL.analyze(p)
    assert [r.code for r in res.reasons] == ["URGENCY_LANGUAGE"]
    assert res.score == 10
    assert combine({"rules": res}).verdict == Verdict.SAFE


# ---- NO_EXPERIENCE_HIGH_PAY ----------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "No experience required. Earn up to ₹2,000 daily.",
        "No experience needed, salary Rs 60,000/month.",
        "Freshers welcome. Earn Rs 45,000 per month.",
        "No qualification required. Earn Rs 40 k per month.",
    ],
)
def test_no_experience_high_pay_from_text(text):
    assert "NO_EXPERIENCE_HIGH_PAY" in codes(desc_posting(text))


def test_no_experience_but_ordinary_pay_does_not_fire():
    assert "NO_EXPERIENCE_HIGH_PAY" not in codes(desc_posting("No experience required. Rs 15,000 per month."))


def test_high_pay_but_experience_required_does_not_fire():
    assert "NO_EXPERIENCE_HIGH_PAY" not in codes(desc_posting("Rs 80,000 per month for experienced engineers."))


def test_no_experience_without_any_pay_does_not_fire():
    assert "NO_EXPERIENCE_HIGH_PAY" not in codes(desc_posting("No experience required."))


def test_no_experience_high_pay_from_fields():
    p = desc_posting("Freshers welcome.", salary_max=80000, salary_period="month")
    assert "NO_EXPERIENCE_HIGH_PAY" in codes(p)
    q = desc_posting("No experience required.", salary_max=1_200_000, salary_period="year")
    assert "NO_EXPERIENCE_HIGH_PAY" in codes(q)  # 100k/month


def test_non_inr_salary_field_is_ignored():
    p = desc_posting("No experience required.", salary_max=9000, salary_currency="USD", salary_period="month")
    assert "NO_EXPERIENCE_HIGH_PAY" not in codes(p)


def test_lpa_is_converted():
    assert "NO_EXPERIENCE_HIGH_PAY" in codes(desc_posting("No experience required. Package 12 LPA."))
    assert "NO_EXPERIENCE_HIGH_PAY" not in codes(desc_posting("No experience required. Package 3.6 LPA."))


# ---- VAGUE_DUTIES ----------------------------------------------------------------------------

def test_vague_short_description():
    p = JobPosting(title="Executive", description="We need smart people to work from home and earn well with us now")
    assert "VAGUE_DUTIES" in codes(p)


def test_vague_empty_description():
    assert "VAGUE_DUTIES" in codes(posting(description=""))


def test_long_description_without_duty_cues_is_vague():
    desc = " ".join(["great culture amazing perks and wonderful colleagues"] * 8)
    assert "VAGUE_DUTIES" in codes(posting(description=desc))


def test_long_description_with_duties_is_not_vague():
    assert "VAGUE_DUTIES" not in codes(posting())


def test_concrete_work_summary_without_duty_heading_is_not_vague():
    description = (
        "Work includes system design, software development, deployment, migration, "
        "automation, reliability work, troubleshooting, cross-team collaboration, "
        "and supporting operational improvements for customers."
    )
    assert "VAGUE_DUTIES" not in codes(posting(description=description))


# ---- SENSITIVE_DATA_REQUEST ----------------------------------------------------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Send your Aadhaar and bank details to our HR before the interview.",
        "Please share your Aadhar card photo.",
        "Submit PAN card copy and bank account number.",
        "Share the OTP you receive to verify your profile.",
        "Upload your passport scan to proceed.",
        "Aadhaar and bank details are required.",
        "We ask for Aadhaar and bank details before the interview.",
        "Provide your adhar number.",
    ],
)
def test_sensitive_positive(text):
    assert "SENSITIVE_DATA_REQUEST" in codes(desc_posting(text))


@pytest.mark.parametrize(
    "text",
    [
        "Pan India deployment, multiple locations.",
        "Attach a passport size photograph.",
        "Never share your OTP or bank details with anyone.",
        "Bring your original Aadhaar at the time of joining.",
        "Aadhaar card is required after selection for verification.",
        "Valid passport required for travel.",  # weak term needs a request verb before it
        # real Kaggle legit row (Chef de partie): a photo request, not a passport request
        "Send your cv with pictures only, preferably 2, one passport type and one full body.",
    ],
)
def test_sensitive_negative(text):
    assert "SENSITIVE_DATA_REQUEST" not in codes(desc_posting(text))


def test_sensitive_request_hits_the_floor():
    rules = SIGNAL.analyze(desc_posting("Share your Aadhaar and bank details before the interview."))
    out = combine({"rules": rules})
    assert out.risk_score >= 70 and out.verdict == Verdict.LIKELY_SCAM


# ---- GUARANTEED_JOB -------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text", ["100% placement guarantee.", "Guaranteed job for all.", "Direct joining, no interview.", "Assured placement."]
)
def test_guaranteed_positive(text):
    assert "GUARANTEED_JOB" in codes(desc_posting(text))


def test_guaranteed_negated():
    assert "GUARANTEED_JOB" not in codes(desc_posting("We do not guarantee placement."))


# ---- SHORTENED_LINKS --------------------------------------------------------------------------------

def test_shortened_link_in_contact_links():
    assert "SHORTENED_LINKS" in codes(posting(contact_links=("https://bit.ly/abc123",)))


def test_shortened_link_bare_in_text():
    assert "SHORTENED_LINKS" in codes(desc_posting("Apply at tinyurl.com/xyz now."))


@pytest.mark.parametrize(
    "link", ["https://careers.acme.com/jobs/1", "https://wa.me/910000000000", "https://orbit.ly/x"]
)
def test_not_a_shortener(link):
    assert "SHORTENED_LINKS" not in codes(posting(contact_links=(link,)))


# ---- MISSING_COMPANY ------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "name",
    [None, "", "   ", "Leading MNC", "Reputed Company", "A reputed IT company", "Confidential", "N/A",
     "UNKNOWN_ENTITY", "Unknown", "Top MNC Firm"],
)
def test_missing_or_generic_company(name):
    assert "MISSING_COMPANY" in codes(posting(company_name=name))


@pytest.mark.parametrize("name", ["Infosys Limited", "Premier Industries Pvt Ltd", "Top Gear Motors", "Acme"])
def test_real_company_names(name):
    assert "MISSING_COMPANY" not in codes(posting(company_name=name))


# ---- EXCESSIVE_CAPS_PUNCT ------------------------------------------------------------------------------------

def test_caps_punct_triple_exclamation():
    assert "EXCESSIVE_CAPS_PUNCT" in codes(desc_posting("Great opportunity!!!"))


def test_caps_heavy_text():
    assert "EXCESSIVE_CAPS_PUNCT" in codes(
        posting(description="URGENT HIRING FOR FRESHERS REQUIRED NOW JOIN IMMEDIATELY EARN MONEY ANYWHERE. you will work")
    )


def test_emoji_heavy():
    assert "EXCESSIVE_CAPS_PUNCT" in codes(desc_posting("\U0001F4B0\U0001F4B0\U0001F4B0\U0001F4B0\U0001F4B0 earn big"))


def test_few_acronyms_and_two_emoji_are_fine():
    assert "EXCESSIVE_CAPS_PUNCT" not in codes(desc_posting("Experience with SQL, AWS and REST APIs. \U0001F680\U0001F680"))


# ---- spec case 4: tiny posting -------------------------------------------------------------------------

def test_tiny_posting_does_not_crash_and_is_low_confidence():
    p = JobPosting(title="Executive", description="Need smart people for work from home job apply fast")
    res = SIGNAL.analyze(p)
    assert "VAGUE_DUTIES" in {r.code for r in res.reasons}
    out = combine({"rules": res})
    assert out.confidence == Confidence.LOW
    assert "VAGUE_DUTIES" in {r.code for r in out.reasons}


# ---- spec case 1 (rules part) and spec case 5 -------------------------------------------------------------

def test_spec_case_1_rules_part():
    p = JobPosting(
        title="Data entry",
        description=(
            "Data entry, work from home. Pay Rs 500 registration fee. Rs 60,000/month, no experience. "
            "Contact via Telegram."
        ),
        company_name="Quick Work Solutions",
        contact_email="quickwork@gmail.com",
    )
    c = codes(p)
    assert {"UPFRONT_FEE", "OFF_PLATFORM_CHAT", "FREE_EMAIL_DOMAIN", "NO_EXPERIENCE_HIGH_PAY"} <= c


def test_spec_case_5_aadhaar_and_bank_before_interview():
    p = JobPosting(
        title="Executive",
        description="We ask for Aadhaar and bank details before the interview.",
        company_name="Alpha Services",
    )
    assert "SENSITIVE_DATA_REQUEST" in codes(p)
    assert combine({"rules": SIGNAL.analyze(p)}).verdict == Verdict.LIKELY_SCAM


# ---- example_job_postings.md (repo root) --------------------------------------------------------------------

EXAMPLES_MD = Path(__file__).resolve().parents[2] / "example_job_postings.md"


def _load_examples():
    text = EXAMPLES_MD.read_text(encoding="utf-8")
    out = {}
    for n, block in re.findall(r"## \S+ Example (\d):[^\n]*\n(.*?)(?=\n---|\Z)", text, flags=re.S):
        lines = [ln for ln in block.splitlines() if not ln.startswith("*Use this") and ln.strip() != "```"]
        body = "\n".join(lines).strip()
        fields = dict(re.findall(r"^(Company|Role|Location|Salary):\s*(.+)$", body, flags=re.M))
        out[int(n)] = JobPosting(
            title=fields.get("Role", ""),
            description=body,
            company_name=fields.get("Company"),
            location=fields.get("Location"),
        )
    return out


@pytest.fixture(scope="module")
def examples():
    if not EXAMPLES_MD.exists():
        pytest.skip("example_job_postings.md not found at repo root")
    ex = _load_examples()
    assert set(ex) == {1, 2, 3}
    return ex


def test_example_1_high_risk(examples):
    res = SIGNAL.analyze(examples[1])
    c = {r.code for r in res.reasons}
    assert {"UPFRONT_FEE", "OFF_PLATFORM_CHAT", "FREE_EMAIL_DOMAIN", "SENSITIVE_DATA_REQUEST",
            "URGENCY_LANGUAGE", "NO_EXPERIENCE_HIGH_PAY"} <= c  # "Aadhar" spelling is matched
    assert res.score == 100
    assert combine({"rules": res}).verdict == Verdict.LIKELY_SCAM


def test_example_3_infosys_is_clean_despite_no_fees_wording(examples):
    res = SIGNAL.analyze(examples[3])
    assert "UPFRONT_FEE" not in {r.code for r in res.reasons}
    assert "SENSITIVE_DATA_REQUEST" not in {r.code for r in res.reasons}
    assert res.score == 0
    assert combine({"rules": res}).verdict == Verdict.SAFE


def test_example_2_is_not_flagged_by_rules_alone(examples):
    # Known gap (architecture notes): rules alone see nothing alarming in Example 2.
    # It is a tuning case for the other signals and thresholds, not a spec case.
    res = SIGNAL.analyze(examples[2])
    c = {r.code for r in res.reasons}
    assert "UPFRONT_FEE" not in c and "SENSITIVE_DATA_REQUEST" not in c
    assert combine({"rules": res}).verdict == Verdict.SAFE


# ---- robustness --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "p",
    [
        JobPosting(title="", description=""),
        JobPosting(title="x", description="y", contact_links=("", "not a url", "http://[bad")),
        JobPosting(title="\u202e\u0000weird", description="\U0001F4B0" * 50 + "!!!!" * 20),
        JobPosting(title="t", description="d", contact_email="@@@", company_website="://"),
    ],
)
def test_never_crashes_on_odd_input(p):
    res = SIGNAL.analyze(p)
    assert 0 <= res.score <= 100


def test_large_input_is_fast():
    big = ("pay no experience whatsapp aadhaar fee " * 6000) + " ".join(["WORD"] * 5000)
    t0 = time.perf_counter()
    SIGNAL.analyze(JobPosting(title="t", description=big))
    assert time.perf_counter() - t0 < 3.0
