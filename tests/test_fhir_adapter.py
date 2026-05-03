import pytest

from app.fhir.adapter import get_patient_card


class StubClient:
    def __init__(self) -> None:
        self.search_calls: list[tuple[str, dict]] = []

    async def get(self, path: str) -> dict:
        assert path == "Patient/patient-1"
        return {
            "resourceType": "Patient",
            "id": "patient-1",
            "name": [{"given": ["Pat"], "family": "Example"}],
        }

    async def search(self, resource: str, params: dict) -> list[dict]:
        self.search_calls.append((resource, params))
        if resource == "MedicationRequest":
            return [
                {
                    "resourceType": "MedicationRequest",
                    "id": f"med-{i}",
                    "medicationCodeableConcept": {"text": f"Medication {i}"},
                }
                for i in range(6)
            ]
        return []


@pytest.mark.asyncio
async def test_patient_card_does_not_cap_active_medications() -> None:
    client = StubClient()

    result = await get_patient_card(client, patient_id="patient-1")  # type: ignore[arg-type]

    assert len(result["data"]["active_medications"]) == 6
    assert ("MedicationRequest", {"patient": "patient-1", "status": "active"}) in client.search_calls
    assert "MedicationRequest/med-5" in result["sources"]
