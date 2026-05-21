"""High-level FHIR fetchers for the clinical co-pilot.

Each function returns the data the agent needs PLUS a `sources` list of FHIR
resource references (`Patient/123`, `Observation/8821`, ...). The verification
node downstream rejects any agent claim not backed by a source ID from a
tool call in the same conversation.
"""

import re
from typing import TypedDict

from app.fhir.client import FhirClient

FHIR_ID_RE = re.compile(r"[A-Za-z0-9\-.]{1,64}")


class SourcedResult(TypedDict):
    data: dict | list
    sources: list[str]


def _ref(resource: dict) -> str:
    """Format a FHIR resource as a citation reference, e.g. 'Patient/123'."""
    return f"{resource['resourceType']}/{resource['id']}"


def _validate_fhir_id(resource_id: str, *, field_name: str = "resource_id") -> str:
    """Validate a FHIR id before it is interpolated into a URL path."""
    if not FHIR_ID_RE.fullmatch(resource_id):
        raise ValueError(f"Invalid FHIR {field_name}: {resource_id!r}")
    return resource_id


async def resolve_patient(
    client: FhirClient,
    *,
    query: str,
    doctor_panel_ids: list[str] | None = None,
) -> SourcedResult:
    """Resolve a free-text patient reference (bed number, last name, MRN) to a Patient.

    Returns the best match with an `alternatives` list when ambiguous so the
    agent can ask the doctor to disambiguate rather than guessing.
    """
    # Try MRN first (most precise), then last name, then bed number lookup
    # via the related Encounter.location. For now this is a simple name search;
    # bed and MRN paths are TODO once we have demo data shaped.
    matches = await client.search("Patient", {"family": query, "_count": 5})

    if doctor_panel_ids:
        matches = [p for p in matches if p["id"] in doctor_panel_ids]

    if not matches:
        return {"data": {"found": False, "query": query}, "sources": []}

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


async def get_patient_card(client: FhirClient, *, patient_id: str) -> SourcedResult:
    """Fetch the structured data that powers the right-side patient card."""
    patient_id = _validate_fhir_id(patient_id, field_name="patient_id")
    patient = await client.get(f"Patient/{patient_id}")

    encounters = await client.search(
        "Encounter", {"patient": patient_id, "status": "in-progress", "_count": 1}
    )
    allergies = await client.search("AllergyIntolerance", {"patient": patient_id})
    problems = await client.search("Condition", {"patient": patient_id, "clinical-status": "active"})
    meds = await client.search(
        "MedicationRequest", {"patient": patient_id, "status": "active", "_count": 5}
    )
    vitals = await client.search(
        "Observation",
        {"patient": patient_id, "category": "vital-signs", "_sort": "-date", "_count": 5},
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

    # FHIR date allows partial values (YYYY or YYYY-MM); omit age rather than
    # crashing or showing a misleading value when the exact day is unknown.
    if len(birth_date) != 10:
        return None

    try:
        born = date.fromisoformat(birth_date)
    except ValueError:
        return None

    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _codeable_text(value: dict | None) -> str | None:
    if not isinstance(value, dict):
        return None

    if value.get("text"):
        return value["text"]

    for coding in value.get("coding") or []:
        if isinstance(coding, dict) and coding.get("display"):
            return coding["display"]

    return None


def _first_codeable_text(values: list | None) -> str | None:
    for value in values or []:
        text = _codeable_text(value)
        if text:
            return text
    return None


def _format_allergy(a: dict) -> dict:
    return {
        "id": a["id"],
        "substance": _codeable_text(a.get("code")),
        "reaction": [
            _first_codeable_text(r.get("manifestation"))
            for r in a.get("reaction", [])
            if isinstance(r, dict)
        ],
        "severity": a.get("criticality"),
    }


def _format_condition(c: dict) -> dict:
    return {
        "id": c["id"],
        "name": _codeable_text(c.get("code")),
        "onset": c.get("onsetDateTime"),
    }


def _format_med(m: dict) -> dict:
    dosage = (m.get("dosageInstruction") or [{}])[0]
    return {
        "id": m["id"],
        "drug": _codeable_text(m.get("medicationCodeableConcept")),
        "dose_text": dosage.get("text"),
        "started": m.get("authoredOn"),
    }


def _format_vital(v: dict) -> dict:
    code = _codeable_text(v.get("code"))
    return {
        "id": v["id"],
        "name": code,
        "value": v.get("valueQuantity", {}).get("value"),
        "unit": v.get("valueQuantity", {}).get("unit"),
        "time": v.get("effectiveDateTime"),
    }
