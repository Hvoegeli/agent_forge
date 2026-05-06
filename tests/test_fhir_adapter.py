import asyncio
import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

import pytest

from app.fhir.adapter import (
    PatientAccessDeniedError,
    get_patient_card,
    resolve_patient,
)


class FakeFhirClient:
    def __init__(self) -> None:
        self.get_calls: list[str] = []
        self.search_calls: list[tuple[str, dict]] = []

    async def get(self, path: str, params: dict | None = None) -> dict:
        self.get_calls.append(path)
        return {
            "resourceType": "Patient",
            "id": "allowed",
            "name": [{"given": ["Test"], "family": "Patient"}],
        }

    async def search(self, resource: str, params: dict) -> list[dict]:
        self.search_calls.append((resource, params))
        if resource == "Patient":
            return [
                {
                    "resourceType": "Patient",
                    "id": "blocked",
                    "name": [{"given": ["Blocked"], "family": "Patient"}],
                }
            ]
        return []


def test_resolve_patient_empty_panel_returns_no_match() -> None:
    client = FakeFhirClient()

    result = asyncio.run(resolve_patient(client, query="Patient", doctor_panel_ids=[]))

    assert result == {"data": {"found": False, "query": "Patient"}, "sources": []}


def test_get_patient_card_denies_patient_outside_panel_before_fetch() -> None:
    client = FakeFhirClient()

    with pytest.raises(PatientAccessDeniedError):
        asyncio.run(get_patient_card(client, patient_id="blocked", doctor_panel_ids=["allowed"]))

    assert client.get_calls == []
    assert client.search_calls == []
