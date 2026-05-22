"""High-level FHIR fetchers for the clinical co-pilot.

Each function returns the data the agent needs PLUS a `sources` list of FHIR
resource references (`Patient/123`, `Observation/8821`, ...). The verification
node downstream rejects any agent claim not backed by a source ID from a
tool call in the same conversation.
"""

from typing import TypedDict

from app.fhir.client import FhirClient


class SourcedResult(TypedDict):
    data: dict | list
    sources: list[str]


def _ref(resource: dict) -> str:
    """Format a FHIR resource as a citation reference, e.g. 'Patient/123'."""
    return f"{resource['resourceType']}/{resource['id']}"


async def resolve_patient(
    client: FhirClient,
    *,
    query: str,
    doctor_panel_ids: list[str],
) -> SourcedResult:
    """Resolve a free-text patient reference (bed number, last name, MRN) to a Patient.

    Returns the best match with an `alternatives` list when ambiguous so the
    agent can ask the doctor to disambiguate rather than guessing.
    """
    # Try MRN first (most precise), then last name, then bed number lookup
    # via the related Encounter.location. For now this is a simple name search;
    # bed and MRN paths are TODO once we have demo data shaped.
    matches = await client.search("Patient", {"family": query, "_count": 5}, max_results=5)

    panel_ids = set(doctor_panel_ids)
    matches = [p for p in matches if p["id"] in panel_ids]

    if not matches:
        return {"data": {"found": False, "query": query}, "sources": []}

    if len(matches) > 1:
        return {
            "data": {
                "found": False,
                "ambiguous": True,
                "query": query,
                "alternatives": [
                    {"patient_id": p["id"], "name": _format_name(p)} for p in matches
                ],
            },
            "sources": [_ref(p) for p in matches],
        }

    best = matches[0]
    return {
        "data": {
            "found": True,
            "patient_id": best["id"],
            "name": _format_name(best),
            "alternatives": [
                {"patient_id": p["id"], "name": _format_name(p)} for p in matches[1:]
            ],
        },
        "sources": [_ref(p) for p in matches],
    }


async def get_patient_card(
    client: FhirClient, *, patient_id: str, doctor_panel_ids: list[str]
) -> SourcedResult:
    """Fetch the structured data that powers the right-side patient card."""
    if patient_id not in set(doctor_panel_ids):
        return {
            "data": {"error": "not_authorized", "patient_id": patient_id},
            "sources": [],
        }

    patient = await client.get(f"Patient/{patient_id}")

    encounters = await client.search(
        "Encounter",
        {"patient": patient_id, "status": "in-progress", "_count": 1},
        max_results=1,
    )
    allergies = await client.search("AllergyIntolerance", {"patient": patient_id})
    problems = await client.search("Condition", {"patient": patient_id, "clinical-status": "active"})
    meds = await client.search(
        "MedicationRequest", {"patient": patient_id, "status": "active"}
    )
    vitals = await client.search(
        "Observation",
        {"patient": patient_id, "category": "vital-signs", "_sort": "-date", "_count": 5},
        max_results=5,
    )

    sources = (
        [_ref(patient)]
        + [_ref(e) for e in encounters]
        + [_ref(a) for a in allergies]
        + [_ref(p) for p in problems]
        + [_ref(m) for m in meds]
        + [_ref(v) for v in vitals]
    )

    return {
        "data": {
            "name": _format_name(patient),
            "mrn": patient_id,
            "age": _calc_age(patient.get("birthDate")),
            "sex": patient.get("gender"),
            "current_encounter": encounters[0] if encounters else None,
            "allergies": [_format_allergy(a) for a in allergies],
            "active_problems": [_format_condition(c) for c in problems],
            "active_medications": [_format_med(m) for m in meds],
            "recent_vitals": [_format_vital(v) for v in vitals],
        },
        "sources": sources,
    }


# ─── formatters ──────────────────────────────────────────────────────────


def _format_name(patient: dict) -> str:
    name = (patient.get("name") or [{}])[0]
    given = " ".join(name.get("given", []))
    family = name.get("family", "")
    return f"{given} {family}".strip() or "(unknown)"


def _calc_age(birth_date: str | None) -> int | None:
    if not birth_date:
        return None
    from datetime import date

    born = date.fromisoformat(birth_date)
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _coding_text(code: dict | None) -> str | None:
    code = code or {}
    coding = code.get("coding") or [{}]
    return code.get("text") or coding[0].get("display")


def _format_allergy(a: dict) -> dict:
    return {
        "id": a["id"],
        "substance": _coding_text(a.get("code")),
        "reaction": [
            (r.get("manifestation") or [{}])[0].get("text") for r in a.get("reaction", [])
        ],
        "severity": a.get("criticality"),
    }


def _format_condition(c: dict) -> dict:
    return {
        "id": c["id"],
        "name": _coding_text(c.get("code")),
        "onset": c.get("onsetDateTime"),
    }


def _format_med(m: dict) -> dict:
    dosage = (m.get("dosageInstruction") or [{}])[0]
    return {
        "id": m["id"],
        "drug": _coding_text(m.get("medicationCodeableConcept")),
        "dose_text": dosage.get("text"),
        "started": m.get("authoredOn"),
    }


def _format_vital(v: dict) -> dict:
    code = _coding_text(v.get("code"))
    return {
        "id": v["id"],
        "name": code,
        "value": v.get("valueQuantity", {}).get("value"),
        "unit": v.get("valueQuantity", {}).get("unit"),
        "time": v.get("effectiveDateTime"),
    }
