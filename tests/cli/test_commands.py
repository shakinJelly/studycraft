import os

from typer.testing import CliRunner

from nanobot.cli.commands import _export_integration_env, app
from nanobot.config.schema import Config


def test_cli_only_exposes_operational_commands() -> None:
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    for command in ("gateway", "onboard", "status", "channels"):
        assert command in result.stdout
    for removed in ("agent", "serve", "plugins", "provider", "desktop-gateway"):
        assert f"│ {removed} " not in result.stdout


def test_channels_only_exposes_status() -> None:
    result = CliRunner().invoke(app, ["channels", "--help"])

    assert result.exit_code == 0
    assert "status" in result.stdout
    assert "login" not in result.stdout


def test_github_config_token_is_forwarded_to_exec(monkeypatch) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    config = Config()
    config.tools.integrations.github.token = "configured-token"

    _export_integration_env(config)

    assert os.environ["GH_TOKEN"] == "configured-token"


def test_external_github_token_is_forwarded_without_being_replaced(monkeypatch) -> None:
    monkeypatch.setenv("GH_TOKEN", "external-token")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    config = Config()
    config.tools.integrations.github.token = "configured-token"

    _export_integration_env(config)

    assert os.environ["GH_TOKEN"] == "external-token"


def test_github_env_is_unchanged_when_not_configured(monkeypatch) -> None:
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    config = Config()
    _export_integration_env(config)

    assert "GH_TOKEN" not in os.environ
    assert "GITHUB_TOKEN" not in os.environ
