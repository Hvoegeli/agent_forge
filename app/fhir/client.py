"""OpenEMR FHIR client.

Uses SMART-on-FHIR Backend Services auth (`private_key_jwt`):
  1. We sign a short-lived JWT assertion with our private RSA key.
  2. POST that assertion to /oauth2/default/token with grant_type=client_credentials.
  3. Get a system-level access token.
  4. Cache it until ~30s before expiry, then refresh.

Self-signed cert verification is disabled because the local OpenEMR docker
stack uses a dev cert.
"""

import re
import time
import uuid
from pathlib import Path

import httpx
import jwt

from app.config import settings


class FhirAuthError(RuntimeError):
    """Raised when OAuth credentials are missing or rejected."""


FHIR_ID_RE = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
FHIR_RESOURCE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")


def validate_fhir_id(value: str, *, field_name: str = "FHIR id") -> str:
    """Reject values that cannot safely be used as one FHIR URL path segment."""
    if not FHIR_ID_RE.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"Invalid {field_name}: {value!r}")
    return value


def _validate_relative_path(path: str) -> str:
    """Validate the small set of relative FHIR paths this client supports."""
    normalized = path.strip().lstrip("/")
    segments = normalized.split("/")

    if not normalized or any(segment in {"", ".", ".."} for segment in segments):
        raise ValueError(f"Unsafe FHIR path: {path!r}")

    if len(segments) == 1:
        resource = segments[0]
        if resource == "metadata" or FHIR_RESOURCE_RE.fullmatch(resource):
            return resource
        raise ValueError(f"Unsafe FHIR path: {path!r}")

    if len(segments) == 2:
        resource, resource_id = segments
        if not FHIR_RESOURCE_RE.fullmatch(resource):
            raise ValueError(f"Unsafe FHIR resource type: {resource!r}")
        return f"{resource}/{validate_fhir_id(resource_id)}"

    raise ValueError(f"Unsupported FHIR path: {path!r}")


SCOPES = " ".join(
    [
        "system/Patient.read",
        "system/Encounter.read",
        "system/Observation.read",
        "system/Condition.read",
        "system/AllergyIntolerance.read",
        "system/MedicationRequest.read",
        "system/DocumentReference.read",
        "system/Practitioner.read",
    ]
)


class FhirClient:
    """Async client for OpenEMR's FHIR R4 API with private_key_jwt auth."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._http = httpx.AsyncClient(verify=False, timeout=30)
        self._private_key: bytes | None = None

    def _load_private_key(self) -> bytes:
        if self._private_key is None:
            self._private_key = Path(settings.openemr_private_key_path).read_bytes()
        return self._private_key

    def _build_client_assertion(self) -> str:
        now = int(time.time())
        claims = {
            "iss": settings.openemr_client_id,
            "sub": settings.openemr_client_id,
            "aud": settings.openemr_oauth_token_url,
            "jti": str(uuid.uuid4()),
            "iat": now,
            "exp": now + 300,
        }
        return jwt.encode(
            claims,
            self._load_private_key(),
            algorithm="RS384",
            headers={"kid": settings.openemr_kid},
        )

    async def _ensure_token(self) -> str:
        if self._token and time.time() < self._token_expires_at - 30:
            return self._token

        if not settings.openemr_client_id:
            raise FhirAuthError(
                "OPENEMR_CLIENT_ID not set. Run scripts/register_oauth_client.py first."
            )

        resp = await self._http.post(
            settings.openemr_oauth_token_url,
            data={
                "grant_type": "client_credentials",
                "scope": SCOPES,
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": self._build_client_assertion(),
            },
        )
        if resp.status_code != 200:
            raise FhirAuthError(
                f"OAuth token request failed ({resp.status_code}): {resp.text}\n"
                "If the body says the client is not enabled, log into OpenEMR admin "
                "(https://localhost:9300/, admin/pass) → Admin → System → API Clients "
                "→ enable agent_forge."
            )

        data = resp.json()
        self._token = data["access_token"]
        self._token_expires_at = time.time() + data.get("expires_in", 3600)
        return self._token

    async def get(self, path: str, params: dict | None = None) -> dict:
        """GET a single FHIR resource. `path` is e.g. 'Patient/123'."""
        safe_path = _validate_relative_path(path)
        url = f"{settings.openemr_fhir_base_url.rstrip('/')}/{safe_path}"
        return await self._get_url(url, params=params)

    async def _get_url(self, url: str, params: dict | None = None) -> dict:
        token = await self._ensure_token()
        resp = await self._http.get(
            url,
            params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/fhir+json"},
        )
        resp.raise_for_status()
        return resp.json()

    async def search(self, resource: str, params: dict, *, all_pages: bool = False) -> list[dict]:
        """Search a FHIR resource. Returns the entries as a flat list of resources."""
        bundle = await self.get(resource, params=params)
        resources = _bundle_resources(bundle)

        seen_next_urls: set[str] = set()
        while all_pages:
            next_url = _next_link(bundle)
            if next_url is None:
                break
            safe_next_url = self._validate_next_url(next_url)
            if safe_next_url in seen_next_urls:
                raise RuntimeError(f"FHIR search pagination loop detected: {safe_next_url}")
            seen_next_urls.add(safe_next_url)

            bundle = await self._get_url(safe_next_url)
            resources.extend(_bundle_resources(bundle))

        return resources

    def _validate_next_url(self, url: str) -> str:
        base = httpx.URL(settings.openemr_fhir_base_url.rstrip("/") + "/")
        candidate = httpx.URL(url)
        base_path = base.path.rstrip("/") + "/"

        if (
            candidate.scheme != base.scheme
            or candidate.host != base.host
            or candidate.port != base.port
            or not candidate.path.startswith(base_path)
        ):
            raise ValueError(f"Unsafe FHIR pagination URL: {url!r}")

        return str(candidate)

    async def aclose(self) -> None:
        await self._http.aclose()


def _bundle_resources(bundle: dict) -> list[dict]:
    return [
        resource
        for entry in bundle.get("entry", [])
        if isinstance(entry, dict) and isinstance((resource := entry.get("resource")), dict)
    ]


def _next_link(bundle: dict) -> str | None:
    for link in bundle.get("link", []):
        if isinstance(link, dict) and link.get("relation") == "next":
            url = link.get("url")
            if isinstance(url, str) and url:
                return url
    return None
