import asyncio

from checks.mca_check import check_mca


def test_analysis_registry_check_cannot_verify_from_name_alone():
    for name in ["Infosys Limited", "Example Pvt Ltd", ""]:
        assert asyncio.run(check_mca(name))["status"] == "unknown"
