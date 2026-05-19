import asyncio
import os

import pytest

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.fhir.adapter import PatientAccessError, get_patient_card, resolve_patient


class FakeFhirClient:
    def __init__(
        self,
        *,
        patient: dict | None = None,
        patient_search_results: list[dict] | None = None,
    ) -> None:
        self.patient = patient or {
            "resourceType": "Patient",
            "id": "allowed",
            "name": [{"given": ["Ada"], "family": "Lovelace"}],
        }
        self.patient_search_results = patient_search_results or []
        self.get_calls: list[str] = []
        self.search_calls: list[tuple[str, dict]] = []

    async def get(self, path: str, params: dict | None = None) -> dict:
        self.get_calls.append(path)
        if path.startswith("Patient/"):
            return self.patient
        raise AssertionError(f"Unexpected get call: {path}")

    async def search(self, resource: str, params: dict) -> list[dict]:
        self.search_calls.append((resource, params))
        if resource == "Patient":
            return self.patient_search_results
        return []


def test_get_patient_card_rejects_out_of_panel_before_fetching() -> None:
    client = FakeFhirClient()

    with pytest.raises(PatientAccessError):
        asyncio.run(
            get_patient_card(
                client,
                patient_id="forbidden",
                doctor_panel_ids=["allowed"],
            )
        )

    assert client.get_calls == []
    assert client.search_calls == []


def test_get_patient_card_fetches_authorized_patient() -> None:
    client = FakeFhirClient()

    result = asyncio.run(
        get_patient_card(
            client,
            patient_id="allowed",
            doctor_panel_ids=["allowed"],
        )
    )

    assert result["data"]["name"] == "Ada Lovelace"
    assert result["sources"] == ["Patient/allowed"]
    assert client.get_calls == ["Patient/allowed"]


def test_resolve_patient_empty_panel_returns_no_match_without_searching() -> None:
    client = FakeFhirClient()

    result = asyncio.run(
        resolve_patient(
            client,
            query="Lovelace",
            doctor_panel_ids=[],
        )
    )

    assert result == {"data": {"found": False, "query": "Lovelace"}, "sources": []}
    assert client.search_calls == []


def test_resolve_patient_limits_search_to_authorized_panel_and_filters_response() -> None:
    client = FakeFhirClient(
        patient_search_results=[
            {
                "resourceType": "Patient",
                "id": "allowed",
                "name": [{"given": ["Ada"], "family": "Lovelace"}],
            },
            {
                "resourceType": "Patient",
                "id": "forbidden",
                "name": [{"given": ["Grace"], "family": "Lovelace"}],
            },
        ]
    )

    result = asyncio.run(
        resolve_patient(
            client,
            query="Lovelace",
            doctor_panel_ids=["allowed"],
        )
    )

    assert client.search_calls == [
        ("Patient", {"family": "Lovelace", "_id": "allowed", "_count": 5})
    ]
    assert result == {
        "data": {
            "found": True,
            "patient_id": "allowed",
            "name": "Ada Lovelace",
            "alternatives": [],
        },
        "sources": ["Patient/allowed"],
    }
