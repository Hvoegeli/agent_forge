import asyncio

import pytest

from app.fhir.client import FhirClient


class MockResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._payload


class MockHttp:
    def __init__(self, responses: list[dict]) -> None:
        self._responses = responses
        self.calls: list[dict] = []

    async def get(self, url: str, **kwargs: object) -> MockResponse:
        self.calls.append({"url": url, **kwargs})
        return MockResponse(self._responses.pop(0))


def _client_with_http(http: MockHttp) -> FhirClient:
    client = FhirClient.__new__(FhirClient)
    client._http = http  # type: ignore[assignment]
    client._token = "token"
    client._token_expires_at = 9_999_999_999
    client._private_key = None
    return client


def test_search_returns_resources_from_all_bundle_pages() -> None:
    async def run_test() -> None:
        http = MockHttp(
            [
                {
                    "resourceType": "Bundle",
                    "entry": [{"resource": {"id": "med-1"}}],
                    "link": [{"relation": "next", "url": "MedicationRequest?page=2"}],
                },
                {
                    "resourceType": "Bundle",
                    "entry": [{"resource": {"id": "med-2"}}],
                },
            ]
        )

        resources = await _client_with_http(http).search(
            "MedicationRequest",
            {"patient": "p1", "status": "active"},
        )

        assert resources == [{"id": "med-1"}, {"id": "med-2"}]
        assert [call["url"] for call in http.calls] == [
            "https://localhost:9300/apis/default/fhir/MedicationRequest",
            "https://localhost:9300/apis/default/fhir/MedicationRequest?page=2",
        ]

    asyncio.run(run_test())


def test_search_respects_max_results_without_fetching_extra_pages() -> None:
    async def run_test() -> None:
        http = MockHttp(
            [
                {
                    "resourceType": "Bundle",
                    "entry": [{"resource": {"id": "vital-1"}}, {"resource": {"id": "vital-2"}}],
                    "link": [{"relation": "next", "url": "Observation?page=2"}],
                },
            ]
        )

        resources = await _client_with_http(http).search(
            "Observation",
            {"patient": "p1", "_count": 2},
            max_results=1,
        )

        assert resources == [{"id": "vital-1"}]
        assert [call["url"] for call in http.calls] == [
            "https://localhost:9300/apis/default/fhir/Observation"
        ]

    asyncio.run(run_test())


def test_search_detects_repeated_next_links() -> None:
    async def run_test() -> None:
        http = MockHttp(
            [
                {
                    "resourceType": "Bundle",
                    "entry": [{"resource": {"id": "med-1"}}],
                    "link": [{"relation": "next", "url": "MedicationRequest?page=2"}],
                },
                {
                    "resourceType": "Bundle",
                    "entry": [{"resource": {"id": "med-2"}}],
                    "link": [{"relation": "next", "url": "MedicationRequest?page=2"}],
                },
            ]
        )

        with pytest.raises(RuntimeError, match="pagination loop"):
            await _client_with_http(http).search("MedicationRequest", {"patient": "p1"})

    asyncio.run(run_test())
