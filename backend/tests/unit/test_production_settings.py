"""M9.1 hardening: production refuses the development secrets from .env.example."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from tests.helpers import make_settings

ENV_EXAMPLE = Path(__file__).resolve().parents[3] / ".env.example"
STRONG = {
    "jwt_secret": "x7Q2-prod-jwt-secret-from-ssm-0123456789abcdef",
    "webhook_master_key": "k9W4-prod-webhook-key-from-ssm-0123456789abcdef",
}


def example_value(name: str) -> str:
    for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1]
    raise AssertionError(f"{name} not in .env.example")


@pytest.mark.parametrize(
    ("field", "env_name"),
    [("jwt_secret", "LG_JWT_SECRET"), ("webhook_master_key", "LG_WEBHOOK_MASTER_KEY")],
)
def test_production_refuses_the_example_secrets(field: str, env_name: str) -> None:
    values: dict[str, Any] = {**STRONG, field: example_value(env_name)}
    with pytest.raises(ValidationError, match=env_name):
        make_settings(env="production", **values)


def test_production_refuses_insecure_webhooks() -> None:
    with pytest.raises(ValidationError, match="LG_WEBHOOK_ALLOW_INSECURE"):
        make_settings(env="production", webhook_allow_insecure=True, **STRONG)


def test_production_accepts_real_secrets_and_unset_ones() -> None:
    assert make_settings(env="production", **STRONG).env == "production"
    assert make_settings(env="production").jwt_secret is None  # JWKS-only deployment


@pytest.mark.parametrize("env", ["local", "test", "ci", "staging"])
def test_other_environments_keep_the_dev_values(env: str) -> None:
    settings = make_settings(
        env=env,
        jwt_secret=example_value("LG_JWT_SECRET"),
        webhook_master_key=example_value("LG_WEBHOOK_MASTER_KEY"),
        webhook_allow_insecure=True,
    )
    assert settings.webhook_allow_insecure
