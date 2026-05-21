import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

import pytest

from app.fhir.adapter import get_patient_card


class NoCallClient:
    async def get(self, path: str, params: dict | None = None) -> dict:
        raise AssertionError(f"unexpected GET {path}")

    async def search(self, resource: str, params: dict) -> list[dict]:
        raise AssertionError(f"unexpected search {resource}")


class PatientCardClient:
    async def get(self, path: str, params: dict | None = None) -> dict:
        assert path == "Patient/pat-1"
        return {
            "resourceType": "Patient",
            "id": "pat-1",
            "name": [],
            "birthDate": "1980",
            "gender": "female",
        }

    async def search(self, resource: str, params: dict) -> list[dict]:
        resources = {
            "Encounter": [],
            "AllergyIntolerance": [
                {
                    "resourceType": "AllergyIntolerance",
                    "id": "allergy-1",
                    "code": {"coding": []},
                    "reaction": [{"manifestation": []}],
                    "criticality": "high",
                }
            ],
            "Condition": [
                {
                    "resourceType": "Condition",
                    "id": "condition-1",
                    "code": {"coding": []},
                }
            ],
            "MedicationRequest": [
                {
                    "resourceType": "MedicationRequest",
                    "id": "med-1",
                    "medicationCodeableConcept": {"coding": []},
                    "dosageInstruction": [],
                }
            ],
            "Observation": [
                {
                    "resourceType": "Observation",
                    "id": "vital-1",
                    "code": {"coding": []},
                    "valueQuantity": {"value": 98.6, "unit": "F"},
                }
            ],
        }
        return resources[resource]


@pytest.mark.asyncio
async def test_get_patient_card_rejects_invalid_patient_id_before_request() -> None:
    with pytest.raises(ValueError, match="Invalid FHIR patient_id"):
        await get_patient_card(NoCallClient(), patient_id="../metadata")


@pytest.mark.asyncio
async def test_get_patient_card_tolerates_empty_coding_and_partial_birthdate() -> None:
    result = await get_patient_card(PatientCardClient(), patient_id="pat-1")

    assert result["data"]["name"] == "(unknown)"
    assert result["data"]["age"] is None
    assert result["data"]["allergies"] == [
        {
            "id": "allergy-1",
            "substance": None,
            "reaction": [None],
            "severity": "high",
        }
    ]
    assert result["data"]["active_problems"] == [
        {"id": "condition-1", "name": None, "onset": None}
    ]
    assert result["data"]["active_medications"] == [
        {"id": "med-1", "drug": None, "dose_text": None, "started": None}
    ]
    assert result["data"]["recent_vitals"] == [
        {"id": "vital-1", "name": None, "value": 98.6, "unit": "F", "time": None}
    ]
    assert result["sources"] == [
        "Patient/pat-1",
        "AllergyIntolerance/allergy-1",
        "Condition/condition-1",
        "MedicationRequest/med-1",
        "Observation/vital-1",
    ]
