import asyncio
import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.fhir.adapter import get_patient_card, resolve_patient


def run(coro):
    return asyncio.run(coro)


class FakeFhirClient:
    def __init__(self):
        self.get_calls = []
        self.search_calls = []

    async def get(self, path, params=None):
        self.get_calls.append((path, params))
        if path == "Patient/p1":
            return {
                "resourceType": "Patient",
                "id": "p1",
                "name": [{"given": ["Ada"], "family": "Lovelace"}],
                "gender": "female",
                "birthDate": "1815-12-10",
            }
        raise AssertionError(f"unexpected get: {path}")

    async def search(self, resource, params, *, max_results=None):
        self.search_calls.append((resource, params, max_results))
        if resource == "Patient":
            return [
                {"resourceType": "Patient", "id": "p1", "name": [{"family": "Smith"}]},
                {"resourceType": "Patient", "id": "p2", "name": [{"family": "Smith"}]},
                {"resourceType": "Patient", "id": "p3", "name": [{"family": "Smith"}]},
            ]
        if resource == "Encounter":
            return []
        if resource == "AllergyIntolerance":
            return [
                {
                    "resourceType": "AllergyIntolerance",
                    "id": "a1",
                    "code": {"coding": []},
                    "reaction": [{"manifestation": []}],
                }
            ]
        if resource == "Condition":
            return [{"resourceType": "Condition", "id": "c1", "code": {"coding": []}}]
        if resource == "MedicationRequest":
            return [
                {
                    "resourceType": "MedicationRequest",
                    "id": f"m{i}",
                    "medicationCodeableConcept": {"text": f"med {i}"},
                }
                for i in range(6)
            ]
        if resource == "Observation":
            return [{"resourceType": "Observation", "id": "v1", "code": {"coding": []}}]
        raise AssertionError(f"unexpected search: {resource}")


def test_get_patient_card_refuses_out_of_panel_without_fetching():
    client = FakeFhirClient()

    result = run(get_patient_card(client, patient_id="p2", doctor_panel_ids=["p1"]))

    assert result == {
        "data": {"error": "not_authorized", "patient_id": "p2"},
        "sources": [],
    }
    assert client.get_calls == []
    assert client.search_calls == []


def test_resolve_patient_requires_disambiguation_with_multiple_panel_matches():
    client = FakeFhirClient()

    result = run(resolve_patient(client, query="Smith", doctor_panel_ids=["p1", "p2"]))

    assert result["data"]["found"] is False
    assert result["data"]["ambiguous"] is True
    assert "patient_id" not in result["data"]
    assert result["data"]["alternatives"] == [
        {"patient_id": "p1", "name": "Smith"},
        {"patient_id": "p2", "name": "Smith"},
    ]
    assert result["sources"] == ["Patient/p1", "Patient/p2"]
    assert client.search_calls == [("Patient", {"family": "Smith", "_count": 5}, 5)]


def test_get_patient_card_handles_sparse_fhir_and_does_not_cap_medications():
    client = FakeFhirClient()

    result = run(get_patient_card(client, patient_id="p1", doctor_panel_ids=["p1"]))

    assert result["data"]["allergies"] == [
        {"id": "a1", "substance": None, "reaction": [None], "severity": None}
    ]
    assert result["data"]["active_problems"] == [{"id": "c1", "name": None, "onset": None}]
    assert len(result["data"]["active_medications"]) == 6
    assert result["data"]["recent_vitals"] == [
        {"id": "v1", "name": None, "value": None, "unit": None, "time": None}
    ]
    med_call = next(call for call in client.search_calls if call[0] == "MedicationRequest")
    assert "_count" not in med_call[1]
