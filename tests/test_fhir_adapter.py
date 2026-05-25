import asyncio
import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.fhir.adapter import resolve_patient


def run(coro):
    return asyncio.run(coro)


class FakeFhirClient:
    def __init__(self, patients):
        self.patients = patients
        self.search_calls = []

    async def search(self, resource, params):
        self.search_calls.append((resource, params))
        assert resource == "Patient"
        return self.patients


def test_resolve_patient_requires_disambiguation_for_multiple_matches():
    client = FakeFhirClient(
        [
            {"resourceType": "Patient", "id": "p1", "name": [{"given": ["Ana"], "family": "Smith"}]},
            {"resourceType": "Patient", "id": "p2", "name": [{"given": ["Bo"], "family": "Smith"}]},
        ]
    )

    result = run(resolve_patient(client, query="Smith"))

    assert result["data"] == {
        "found": False,
        "ambiguous": True,
        "query": "Smith",
        "alternatives": [
            {"patient_id": "p1", "name": "Ana Smith"},
            {"patient_id": "p2", "name": "Bo Smith"},
        ],
    }
    assert result["sources"] == ["Patient/p1", "Patient/p2"]
    assert client.search_calls == [("Patient", {"family": "Smith", "_count": 5})]


def test_resolve_patient_returns_single_match():
    client = FakeFhirClient(
        [
            {
                "resourceType": "Patient",
                "id": "p1",
                "name": [{"given": ["Ana"], "family": "Smith"}],
            }
        ]
    )

    result = run(resolve_patient(client, query="Smith"))

    assert result["data"] == {
        "found": True,
        "patient_id": "p1",
        "name": "Ana Smith",
        "alternatives": [],
    }
    assert result["sources"] == ["Patient/p1"]
