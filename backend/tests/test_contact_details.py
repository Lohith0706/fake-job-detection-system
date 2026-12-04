from __future__ import annotations

from extraction.contact_details import extract_contact_details


def test_extracts_and_normalizes_emails_and_urls() -> None:
    details = extract_contact_details(
        "Apply at careers@example.org or jobs@example.org. "
        "Company: www.example.com/careers, posting: https://jobs.example.net/role."
    )

    assert details.emails == ("careers@example.org", "jobs@example.org")
    assert details.urls == (
        "https://www.example.com/careers",
        "https://jobs.example.net/role",
    )


def test_empty_or_unstructured_text_has_no_contacts() -> None:
    assert extract_contact_details("").emails == ()
    assert extract_contact_details("No contact details are listed.").urls == ()
