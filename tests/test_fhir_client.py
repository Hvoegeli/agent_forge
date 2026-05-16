import asyncio
import os

import httpx
import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.fhir.client import FhirClient


def _bundle(resource_ids: list[str], next_url: str | None = None) -> dict:
    bundle = {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [
            {"resource": {"resourceType": "Observation", "id": resource_id}}
            for resource_id in resource_ids
        ],
    }
    if next_url:
        bundle["link"] = [{"relation": "next", "url": next_url}]
    return bundle


def test_search_follows_fhir_pagination_links() -> None:
    async def run() -> None:
        requested_urls: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requested_urls.append(str(request.url))
            assert request.headers["authorization"] == "Bearer token"
            if "_getpages=abc" in str(request.url):
                return httpx.Response(200, json=_bundle(["second-page"]))
            return httpx.Response(
                200,
                json=_bundle(
                    ["first-page"],
                    "https://localhost:9300/apis/default/fhir/Observation?_getpages=abc",
                ),
            )

        client = FhirClient()
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

        async def fake_token() -> str:
            return "token"

        client._ensure_token = fake_token  # type: ignore[method-assign]
        try:
            resources = await client.search("Observation", {"patient": "p1", "_count": 1})
        finally:
            await client.aclose()

        assert [resource["id"] for resource in resources] == ["first-page", "second-page"]
        assert len(requested_urls) == 2
        assert requested_urls[0] == (
            "https://localhost:9300/apis/default/fhir/Observation?patient=p1&_count=1"
        )
        assert requested_urls[1] == (
            "https://localhost:9300/apis/default/fhir/Observation?_getpages=abc"
        )

    asyncio.run(run())


def test_search_rejects_off_server_pagination_links() -> None:
    async def run() -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=_bundle(
                    ["first-page"],
                    "https://attacker.example/fhir/Observation?_getpages=abc",
                ),
            )

        client = FhirClient()
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(handler))

        async def fake_token() -> str:
            return "token"

        client._ensure_token = fake_token  # type: ignore[method-assign]
        try:
            with pytest.raises(RuntimeError, match="off-server pagination link"):
                await client.search("Observation", {"patient": "p1"})
        finally:
            await client.aclose()

    asyncio.run(run())
