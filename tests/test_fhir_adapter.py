import asyncio
import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.fhir.adapter import resolve_patient


class StubFhirClient:
    def __init__(self, patients):
        self.patients = patients
        self.search_calls = []

    async def search(self, resource: str, params: dict) -> list[dict]:
        self.search_calls.append((resource, params))
        return self.patients


def patient(patient_id: str, given: str, family: str) -> dict:
    return {
        "resourceType": "Patient",
        "id": patient_id,
        "name": [{"given": [given], "family": family}],
    }


def test_resolve_patient_returns_single_unambiguous_match() -> None:
    client = StubFhirClient([patient("p1", "Ada", "Lovelace")])

    result = asyncio.run(resolve_patient(client, query="Lovelace"))

    assert result == {
        "data": {
            "found": True,
            "patient_id": "p1",
            "name": "Ada Lovelace",
            "alternatives": [],
        },
        "sources": ["Patient/p1"],
    }


def test_resolve_patient_requires_disambiguation_for_multiple_matches() -> None:
    client = StubFhirClient(
        [
            patient("p1", "Ada", "Smith"),
            patient("p2", "Grace", "Smith"),
        ]
    )

    result = asyncio.run(resolve_patient(client, query="Smith"))

    assert result == {
        "data": {
            "found": False,
            "query": "Smith",
            "ambiguous": True,
            "alternatives": [
                {"patient_id": "p1", "name": "Ada Smith"},
                {"patient_id": "p2", "name": "Grace Smith"},
            ],
        },
        "sources": ["Patient/p1", "Patient/p2"],
    }
    assert "patient_id" not in result["data"]
