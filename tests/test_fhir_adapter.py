import asyncio

import pytest

from app.fhir.adapter import (
    PatientAccessDeniedError,
    get_patient_card,
    resolve_patient,
)


class FakeFhirClient:
    def __init__(self) -> None:
        self.get_calls: list[str] = []
        self.search_calls: list[tuple[str, dict, int | None]] = []

    async def get(self, path: str, params: dict | None = None) -> dict:
        self.get_calls.append(path)
        return {
            "resourceType": "Patient",
            "id": "allowed",
            "name": [{"given": ["Allowed"], "family": "Patient"}],
        }

    async def search(
        self,
        resource: str,
        params: dict,
        *,
        max_results: int | None = None,
    ) -> list[dict]:
        self.search_calls.append((resource, params, max_results))
        if resource == "Patient":
            return [
                {
                    "resourceType": "Patient",
                    "id": "blocked",
                    "name": [{"given": ["Blocked"], "family": "Patient"}],
                },
                {
                    "resourceType": "Patient",
                    "id": "allowed",
                    "name": [{"given": ["Allowed"], "family": "Patient"}],
                },
            ]
        if resource == "MedicationRequest":
            return [
                {
                    "resourceType": "MedicationRequest",
                    "id": f"med-{i}",
                    "medicationCodeableConcept": {"text": f"Medication {i}"},
                }
                for i in range(6)
            ]
        if resource == "Observation":
            return [
                {"resourceType": "Observation", "id": f"vital-{i}"}
                for i in range(max_results or 6)
            ]
        return []


def test_resolve_patient_empty_panel_returns_no_match_without_search() -> None:
    client = FakeFhirClient()

    result = asyncio.run(resolve_patient(client, query="Patient", doctor_panel_ids=[]))  # type: ignore[arg-type]

    assert result == {"data": {"found": False, "query": "Patient"}, "sources": []}
    assert client.search_calls == []


def test_resolve_patient_constrains_fhir_search_to_panel() -> None:
    client = FakeFhirClient()

    result = asyncio.run(
        resolve_patient(
            client,
            query="Patient",
            doctor_panel_ids=["allowed"],
        )  # type: ignore[arg-type]
    )

    assert result["data"]["patient_id"] == "allowed"
    assert result["sources"] == ["Patient/allowed"]
    assert client.search_calls == [
        ("Patient", {"family": "Patient", "_id": "allowed", "_count": 1}, None)
    ]


def test_get_patient_card_denies_patient_outside_panel_before_fetch() -> None:
    client = FakeFhirClient()

    with pytest.raises(PatientAccessDeniedError):
        asyncio.run(
            get_patient_card(
                client,
                patient_id="blocked",
                doctor_panel_ids=["allowed"],
            )  # type: ignore[arg-type]
        )

    assert client.get_calls == []
    assert client.search_calls == []


def test_patient_card_does_not_cap_active_medications() -> None:
    client = FakeFhirClient()

    result = asyncio.run(
        get_patient_card(
            client,
            patient_id="allowed",
            doctor_panel_ids=["allowed"],
        )  # type: ignore[arg-type]
    )

    assert len(result["data"]["active_medications"]) == 6
    assert (
        "MedicationRequest",
        {"patient": "allowed", "status": "active"},
        None,
    ) in client.search_calls
    assert (
        "Observation",
        {"patient": "allowed", "category": "vital-signs", "_sort": "-date", "_count": 5},
        5,
    ) in client.search_calls
    assert "MedicationRequest/med-5" in result["sources"]
