import asyncio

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
        client = FhirClient.__new__(FhirClient)
        client._http = http  # type: ignore[assignment]
        client._token = "token"
        client._token_expires_at = 9999999999
        client._private_key = None

        resources = await client.search(
            "MedicationRequest",
            {"patient": "p1", "status": "active"},
        )

        assert resources == [{"id": "med-1"}, {"id": "med-2"}]
        assert [call["url"] for call in http.calls] == [
            "https://localhost:9300/apis/default/fhir/MedicationRequest",
            "https://localhost:9300/apis/default/fhir/MedicationRequest?page=2",
        ]

    asyncio.run(run_test())
