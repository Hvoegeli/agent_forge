import asyncio

import pytest

from app.fhir.client import FhirClient


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class FakeHttp:
    def __init__(self, payloads: list[dict]) -> None:
        self.payloads = payloads
        self.requests: list[dict] = []

    async def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> FakeResponse:
        self.requests.append({"url": url, "params": params, "headers": headers})
        return FakeResponse(self.payloads.pop(0))

    async def aclose(self) -> None:
        return None


def test_get_rejects_path_traversal_before_request() -> None:
    async def run() -> None:
        client = FhirClient()
        try:
            client._http = FakeHttp([])

            with pytest.raises(ValueError, match="FHIR path"):
                await client.get("Patient/123/../../Patient/456")
        finally:
            await client.aclose()

    asyncio.run(run())


def test_search_paginates_complete_results_and_skips_malformed_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        client = FhirClient()
        fake_http = FakeHttp(
            [
                {
                    "entry": [
                        {"resource": {"resourceType": "MedicationRequest", "id": "med-1"}},
                        {"search": {"mode": "outcome"}},
                    ],
                    "link": [
                        {
                            "relation": "next",
                            "url": "https://localhost:9300/apis/default/fhir/MedicationRequest?page=2",
                        }
                    ],
                },
                {"entry": [{"resource": {"resourceType": "MedicationRequest", "id": "med-2"}}]},
            ]
        )
        client._http = fake_http

        async def fake_token() -> str:
            return "token"

        monkeypatch.setattr(client, "_ensure_token", fake_token)

        try:
            resources = await client.search("MedicationRequest", {"patient": "p1"}, all_pages=True)
        finally:
            await client.aclose()

        assert [resource["id"] for resource in resources] == ["med-1", "med-2"]
        assert len(fake_http.requests) == 2
        assert fake_http.requests[0]["params"] == {"patient": "p1"}
        assert fake_http.requests[1]["url"] == (
            "https://localhost:9300/apis/default/fhir/MedicationRequest?page=2"
        )

    asyncio.run(run())
