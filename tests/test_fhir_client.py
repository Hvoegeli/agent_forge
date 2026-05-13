import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.config import Settings
from app.fhir import client as fhir_client


def test_openemr_tls_verification_defaults_to_enabled() -> None:
    settings = Settings(_env_file=None, anthropic_api_key="test-key")

    assert settings.openemr_tls_verify is True


def test_fhir_client_passes_tls_verification_setting(monkeypatch) -> None:
    captured_kwargs = []

    def fake_async_client(**kwargs):
        captured_kwargs.append(kwargs)
        return object()

    monkeypatch.setattr(fhir_client.httpx, "AsyncClient", fake_async_client)
    monkeypatch.setattr(fhir_client.settings, "openemr_tls_verify", False)

    fhir_client.FhirClient()

    assert captured_kwargs == [{"verify": False, "timeout": 30}]
