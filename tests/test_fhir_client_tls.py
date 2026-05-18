import importlib
import sys


def _load_client_module(monkeypatch, *, fhir_url: str, token_url: str, verify_ssl: str | None = None):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENEMR_FHIR_BASE_URL", fhir_url)
    monkeypatch.setenv("OPENEMR_OAUTH_TOKEN_URL", token_url)
    if verify_ssl is None:
        monkeypatch.delenv("OPENEMR_VERIFY_SSL", raising=False)
    else:
        monkeypatch.setenv("OPENEMR_VERIFY_SSL", verify_ssl)

    sys.modules.pop("app.fhir.client", None)
    sys.modules.pop("app.config", None)
    return importlib.import_module("app.fhir.client")


def test_tls_verification_is_disabled_for_default_localhost_dev(monkeypatch):
    client_module = _load_client_module(
        monkeypatch,
        fhir_url="https://localhost:9300/apis/default/fhir",
        token_url="https://localhost:9300/oauth2/default/token",
    )

    assert client_module._openemr_verify_ssl() is False


def test_tls_verification_is_enabled_for_remote_openemr(monkeypatch):
    client_module = _load_client_module(
        monkeypatch,
        fhir_url="https://openemr.example.com/apis/default/fhir",
        token_url="https://openemr.example.com/oauth2/default/token",
    )

    assert client_module._openemr_verify_ssl() is True


def test_tls_verification_is_enabled_when_any_openemr_endpoint_is_remote(monkeypatch):
    client_module = _load_client_module(
        monkeypatch,
        fhir_url="https://openemr.example.com/apis/default/fhir",
        token_url="https://localhost:9300/oauth2/default/token",
    )

    assert client_module._openemr_verify_ssl() is True


def test_explicit_tls_verification_setting_overrides_auto_detection(monkeypatch):
    client_module = _load_client_module(
        monkeypatch,
        fhir_url="https://openemr.example.com/apis/default/fhir",
        token_url="https://openemr.example.com/oauth2/default/token",
        verify_ssl="false",
    )

    assert client_module._openemr_verify_ssl() is False
