import asyncio
import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.fhir.client import FhirClient


def run(coro):
    return asyncio.run(coro)


class PagingClient:
    def __init__(self):
        self.calls = []

    async def get(self, path, params=None):
        self.calls.append((path, params))
        if path == "Patient":
            return {
                "resourceType": "Bundle",
                "entry": [
                    {"resource": {"resourceType": "Patient", "id": "p1"}},
                    {},
                ],
                "link": [{"relation": "next", "url": "https://ehr.test/Patient?page=2"}],
            }
        if path == "https://ehr.test/Patient?page=2":
            return {
                "resourceType": "Bundle",
                "entry": [{"resource": {"resourceType": "Patient", "id": "p2"}}],
            }
        raise AssertionError(f"unexpected page: {path}")


def test_search_follows_bundle_next_links_and_skips_empty_entries():
    client = PagingClient()

    results = run(FhirClient.search(client, "Patient", {"_count": 1}))

    assert results == [
        {"resourceType": "Patient", "id": "p1"},
        {"resourceType": "Patient", "id": "p2"},
    ]
    assert client.calls == [
        ("Patient", {"_count": 1}),
        ("https://ehr.test/Patient?page=2", None),
    ]


def test_search_honors_explicit_max_results_before_following_next_page():
    client = PagingClient()

    results = run(FhirClient.search(client, "Patient", {"_count": 1}, max_results=1))

    assert results == [{"resourceType": "Patient", "id": "p1"}]
    assert client.calls == [("Patient", {"_count": 1})]
