from extraction.institution_directory import institution_website, matches_institution_contact
from extraction.job_fields import extract_job_fields, find_indian_pin
from jobguard.models import JobPosting
from jobguard.signals.rules import RulesSignal

POSTING = """KARPAGAM ACADEMY OF HIGHER EDUCATION (Deemed to be University)
Established Under Section 3 of UGC Act, 1956. Echanari Post, Pollachi Main Road, Coimbatore – 641 021.
REQUIRES
PROFESSORS / ASSOCIATE PROFESSORS / ASSISTANT PROFESSORS & PROFESSOR OF PRACTICE
FACULTY OF ARTS, SCIENCE, COMMERCE AND MANAGEMENT
Computer Science, MCA, Commerce, Management, Mathematics, Tamil and English
Eligibility & Qualification: As per UGC norms
FACULTY OF ENGINEERING
CSE, ECE, EEE, Food Technology, Biotechnology, CIVIL, MECH
Eligibility & Qualification: As per AICTE norms
Interested candidates may apply with detailed CV to careers@karpagam.com
"""


def test_academic_masthead_and_spaced_pin():
    fields = extract_job_fields(POSTING)
    assert fields["company_name"] == "KARPAGAM ACADEMY OF HIGHER EDUCATION"
    assert find_indian_pin(fields["location"]) == "641021"
    assert find_indian_pin("Coimbatore 641\u00a0021") == "641021"
    assert not find_indian_pin("1234567")


def test_academic_format_has_specific_role_information():
    fields = extract_job_fields(POSTING)
    result = RulesSignal().analyze(JobPosting(
        title="Faculty recruitment", description=POSTING, company_name=fields["company_name"]
    ))
    codes = {reason.code for reason in result.reasons}
    assert "MISSING_COMPANY" not in codes
    assert "VAGUE_DUTIES" not in codes


def test_directory_requires_matching_institution_and_recruitment_domain():
    name = "KARPAGAM ACADEMY OF HIGHER EDUCATION"
    assert institution_website(name, "careers@karpagam.com") == "https://kahedu.edu.in/"
    assert not institution_website(name, "careers@gmail.com")
    assert not institution_website("Another University", "careers@karpagam.com")
    assert matches_institution_contact(name, "https://kahedu.edu.in/", "karpagam.com")
    assert not matches_institution_contact(name, "https://other.example/", "karpagam.com")


def test_published_institution_contact_is_not_a_domain_mismatch():
    posting = JobPosting(
        title="Faculty", description=POSTING,
        company_name="KARPAGAM ACADEMY OF HIGHER EDUCATION",
        company_website="https://kahedu.edu.in/",
        contact_email="careers@karpagam.com",
    )
    codes = {r.code for r in RulesSignal().analyze(posting).reasons}
    assert "EMAIL_DOMAIN_MISMATCH" not in codes
