async def check_mca(company_name: str) -> dict:
    """A live corporate registry provider is not configured."""
    return {
        "name": "MCA Registry Check",
        "status": "unknown",
        "detail": ("Company registration was not checked against an official registry."
                   if company_name else "No company name was supplied."),
    }
