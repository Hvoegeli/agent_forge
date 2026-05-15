import os

os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from app.config import Settings
from app.fhir import client as fhir_client


def test_openemr_tls_verification_defaults_to_enabled() -> None:
    settings = Settings(anthropic_api_key="test-key")

    assert settings.openemr_verify_tls is True


def test_fhir_client_passes_tls_verification_setting_to_httpx(monkeypatch) -> None:
    captured_kwargs: dict = {}

    class FakeAsyncClient:
        def __init__(self, **kwargs) -> None:
            captured_kwargs.update(kwargs)

    monkeypatch.setattr(fhir_client.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(fhir_client.settings, "openemr_verify_tls", False)

    fhir_client.FhirClient()

    assert captured_kwargs["verify"] is False
