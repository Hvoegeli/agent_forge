import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

import pytest

from app.fhir.client import FhirClient


class BundleClient(FhirClient):
    def __init__(self, bundle: dict) -> None:
        self.bundle = bundle

    async def get(self, path: str, params: dict | None = None) -> dict:
        return self.bundle


@pytest.mark.asyncio
async def test_search_skips_bundle_entries_without_resource() -> None:
    client = BundleClient(
        {
            "entry": [
                {"resource": {"resourceType": "Patient", "id": "patient-1"}},
                {"search": {"mode": "outcome"}},
                {"resource": None},
                {"resource": "not-a-resource"},
            ]
        }
    )

    assert await client.search("Patient", {"_count": 5}) == [
        {"resourceType": "Patient", "id": "patient-1"}
    ]
