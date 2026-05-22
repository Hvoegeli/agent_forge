import pytest

from scripts import register_oauth_client


def test_save_keys_refuses_to_overwrite_existing_key_material(tmp_path, monkeypatch):
    key_path = tmp_path / "secrets" / "agent_key.pem"
    jwks_path = tmp_path / "secrets" / "agent_jwks.json"
    key_path.parent.mkdir()
    key_path.write_text("existing-key")

    monkeypatch.setattr(register_oauth_client, "KEY_PATH", key_path)
    monkeypatch.setattr(register_oauth_client, "JWKS_PATH", jwks_path)

    with pytest.raises(SystemExit) as exc_info:
        register_oauth_client.save_keys(None, {}, force=False)

    assert "Refusing to overwrite existing OAuth key material" in str(exc_info.value)
    assert key_path.read_text() == "existing-key"
