from __future__ import annotations

from jobguard.models import JobPosting
from jobguard.text_features import clean_text, posting_text, training_text


def test_clean_text_unescapes_html_and_masks_identifiers() -> None:
    cleaned = clean_text(
        "Pay&nbsp; #URL_ab12# #EMAIL_a9# #PHONE_123# &amp; apply"
    )

    assert cleaned == "Pay URLTOKEN EMAILTOKEN PHONETOKEN & apply"


def test_training_text_excludes_company_profile_and_label() -> None:
    text = training_text(
        {
            "title": "Data analyst",
            "location": "Remote",
            "description": "Review applications.",
            "company_profile": "DO NOT TRAIN ON THIS SECRET PROFILE",
            "fraudulent": "1",
        }
    )

    assert text == "Data analyst Remote Review applications."
    assert "secret profile" not in text.lower()
    assert "fraudulent" not in text.lower()


def test_training_and_inference_use_the_same_available_fields() -> None:
    row = {
        "title": "Engineer",
        "location": "Pune",
        "description": "Build software",
        "company_profile": "Ignored",
    }
    posting = JobPosting(
        title="Engineer",
        location="Pune",
        description="Build software",
    )

    assert training_text(row) == posting_text(posting)


def test_missing_text_fields_produce_an_empty_string() -> None:
    assert training_text({"company_profile": "ignored"}) == ""
    assert clean_text(None) == ""
