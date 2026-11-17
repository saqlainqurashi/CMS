from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from seed import policies
from seed.cli import app
from seed.config import ConfigError


def test_local_seed_uses_service_environment_not_banking_credentials(monkeypatch, tmp_path):
    service = tmp_path / "service"
    python = service / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr(policies, "SERVICE_DIR", service)
    monkeypatch.setenv("DATABASE_URL", "banking-credentials")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("POLICY_STRATEGY_DATABASE_URL", raising=False)

    def run(command, **kwargs):
        assert command[0] == str(python)
        assert kwargs["cwd"] == service
        assert "DATABASE_URL" not in kwargs["env"]
        assert kwargs["env"]["APP_ENV"] == "production"  # owning service must refuse it
        assert kwargs["env"]["ALLOW_SYNTHETIC_FIXTURES"] == "true"
        return SimpleNamespace(returncode=0, stdout="loaded synthetic fixtures")

    monkeypatch.setattr(policies.subprocess, "run", run)
    assert policies.seed_policies() == "loaded synthetic fixtures"


def test_docker_seed_resolves_compose_file_from_any_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def run(command, **kwargs):
        assert command[:4] == ["docker", "compose", "-f", str(policies.COMPOSE_FILE)]
        assert policies.COMPOSE_FILE.is_absolute()
        assert command[-6:] == ["policy-strategy-service", "python", "-m", "app.cli", "fixtures", "load"]
        return SimpleNamespace(returncode=0, stdout="loaded synthetic fixtures")

    monkeypatch.setattr(policies.subprocess, "run", run)
    result = CliRunner().invoke(app, ["policies", "seed", "--docker"])
    assert result.exit_code == 0, result.output
    assert "loaded synthetic fixtures" in result.output


def test_child_failures_do_not_expose_database_credentials(monkeypatch):
    monkeypatch.setattr(policies.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(
        returncode=1, stdout="", stderr="postgresql://user:secret@host/db"))
    with pytest.raises(ConfigError, match="Policy seed failed") as error:
        policies.seed_policies(docker=True)
    assert "secret" not in str(error.value)


def test_policy_seed_runs_in_a_clean_environment(monkeypatch, tmp_path):
    import subprocess
    from types import SimpleNamespace

    from seed import policies

    fake_python = tmp_path / ".venv" / "bin" / "python"
    fake_python.parent.mkdir(parents=True)
    fake_python.write_text("")
    monkeypatch.setattr(policies, "SERVICE_DIR", tmp_path)
    monkeypatch.setenv("BUSINESS_DATE_MODE", "seed_run")  # valid for Collections, rejected by the policy service
    monkeypatch.setenv("COLLECTIONS_DATABASE_URL", "postgresql://x:y@h/db")
    monkeypatch.setenv("POLICY_STRATEGY_DATABASE_URL", "postgresql://p:q@h/db")
    seen = {}

    def run(cmd, cwd, env, **kw):
        seen.update(env)
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert policies.seed_policies() == "ok"
    assert "BUSINESS_DATE_MODE" not in seen and "COLLECTIONS_DATABASE_URL" not in seen
    assert seen["DATABASE_URL"] == "postgresql://p:q@h/db" and seen["ALLOW_SYNTHETIC_FIXTURES"] == "true"


def test_policy_seed_failure_shows_a_masked_cause(monkeypatch, tmp_path):
    import subprocess
    from types import SimpleNamespace

    import pytest

    from seed import policies
    from seed.config import ConfigError

    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    monkeypatch.setattr(policies, "SERVICE_DIR", tmp_path)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout="", stderr="boom\nOperationalError: could not connect to postgresql://u:secret@h/db"))
    with pytest.raises(ConfigError) as exc:
        policies.seed_policies()
    assert "OperationalError" in str(exc.value) and "secret" not in str(exc.value)
