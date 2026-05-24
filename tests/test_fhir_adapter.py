import asyncio

import pytest

from app.fhir.adapter import (
    _calc_age,
    _format_allergy,
    _format_condition,
    _format_med,
    _format_vital,
    get_patient_card,
)


class FakeClinicalClient:
    def __init__(self) -> None:
        self.search_calls: list[tuple[str, dict, dict]] = []

    async def get(self, path: str) -> dict:
        assert path == "Patient/p1"
        return {
            "resourceType": "Patient",
            "id": "p1",
            "birthDate": "1980-01-01",
            "name": [{"given": ["Ada"], "family": "Lovelace"}],
        }

    async def search(self, resource: str, params: dict, **kwargs: dict) -> list[dict]:
        self.search_calls.append((resource, params, kwargs))
        if resource == "MedicationRequest":
            return [
                {
                    "resourceType": "MedicationRequest",
                    "id": f"med-{idx}",
                    "medicationCodeableConcept": {"text": f"Medication {idx}"},
                }
                for idx in range(6)
            ]
        return []


def test_get_patient_card_rejects_unsafe_patient_id() -> None:
    async def run() -> None:
        with pytest.raises(ValueError, match="Invalid patient_id"):
            await get_patient_card(FakeClinicalClient(), patient_id="../p2")

    asyncio.run(run())


def test_get_patient_card_fetches_all_active_medications() -> None:
    async def run() -> None:
        client = FakeClinicalClient()
        result = await get_patient_card(client, patient_id="p1")

        med_call = next(call for call in client.search_calls if call[0] == "MedicationRequest")
        assert med_call[1] == {"patient": "p1", "status": "active"}
        assert med_call[2] == {"all_pages": True}
        assert len(result["data"]["active_medications"]) == 6

    asyncio.run(run())


def test_formatters_tolerate_empty_fhir_codings() -> None:
    assert _format_allergy(
        {"id": "allergy-1", "code": {"coding": []}, "reaction": [{"manifestation": []}]}
    ) == {
        "id": "allergy-1",
        "substance": None,
        "reaction": [None],
        "severity": None,
    }
    assert _format_condition({"id": "condition-1", "code": {"coding": []}})["name"] is None
    assert _format_med(
        {"id": "med-1", "medicationCodeableConcept": {"coding": []}, "dosageInstruction": []}
    )["drug"] is None
    assert _format_vital({"id": "vital-1", "code": {"coding": []}})["name"] is None


def test_partial_birth_date_does_not_crash() -> None:
    assert _calc_age("1980") is None
