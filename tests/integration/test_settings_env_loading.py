import os
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from backend.core.config import Settings


def write_env_file(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")


def test_settings_loads_from_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Clear any externally-provided env vars that could override _env_file values
    for key in [
        "SECRET_KEY",
        "DATABASE_URL",
        "TG_API_ID",
        "TG_API_HASH",
        "TG_SESSION_STRING",
        "TG_PHONE",
        "TG_AUTO_LOGIN",
        "GEMINI_API_KEY",
        "VERTEX_PROJECT_ID",
        "VERTEX_LOCATION",
        "VERTEX_MODEL",
        "VERTEX_SERVICE_ACCOUNT_FILE",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "CTRADER_CLIENT_ID",
        "CTRADER_CLIENT_SECRET",
        "CTRADER_ACCESS_TOKEN",
        "CTRADER_ACCOUNT_ID",
        "CTRADER_HOST_TYPE",
        "ADMIN_TG_BOT_TOKEN",
        "ADMIN_TG_USER_ID",
    ]:
        monkeypatch.delenv(key, raising=False)

    env_file = tmp_path / "test.env"
    write_env_file(
        env_file,
        "\n".join(
            [
                "SECRET_KEY=test-secret",
                "DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/db",
                "TG_API_ID=123",
                "TG_API_HASH=abc",
                    "TG_PHONE=+15551234567",
                    "TG_AUTO_LOGIN=true",
                "GEMINI_API_KEY=fake-key",
                    "ADMIN_TG_BOT_TOKEN=bot-token",
                    "ADMIN_TG_USER_ID=999",
                "CTRADER_CLIENT_ID=cid",
                "CTRADER_CLIENT_SECRET=csec",
                "CTRADER_ACCESS_TOKEN=atok",
                "CTRADER_ACCOUNT_ID=123456",
                "CTRADER_HOST_TYPE=demo",
                "",
            ]
        ),
    )

    s = Settings(_env_file=str(env_file))
    assert s.SECRET_KEY == "test-secret"
    assert s.DATABASE_URL.startswith("postgresql+asyncpg://")
    assert s.TG_API_ID == "123"
    assert s.GEMINI_API_KEY == "fake-key"
    assert s.TG_PHONE == "+15551234567"
    assert s.TG_AUTO_LOGIN is True
    assert s.ADMIN_TG_BOT_TOKEN == "bot-token"
    assert s.ADMIN_TG_USER_ID == "999"
    assert s.CTRADER_CLIENT_ID == "cid"
    assert s.CTRADER_ACCOUNT_ID == "123456"
    assert s.CTRADER_HOST_TYPE == "demo"


def test_database_driver_imports_for_asyncpg_url(tmp_path: Path) -> None:
    env_file = tmp_path / "db.env"
    write_env_file(env_file, "DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/db\n")
    s = Settings(_env_file=str(env_file))

    # This should not attempt a network connection; it only loads the dialect/driver.
    engine = create_async_engine(s.DATABASE_URL, echo=False)
    engine.sync_engine.dispose()


def test_database_resolution_prefers_postgres_uri(tmp_path: Path) -> None:
    env_file = tmp_path / "db-priority.env"
    write_env_file(
        env_file,
        "\n".join(
            [
                "POSTGRES_URI=postgresql://user:pass@localhost:5432/prod_db",
                "DATABASE_URL=postgresql://user:pass@localhost:5432/other_db",
                "",
            ]
        ),
    )

    s = Settings(_env_file=str(env_file))
    assert s.resolved_database_url.startswith("postgresql+asyncpg://")
    assert "prod_db" in s.resolved_database_url


def test_database_resolution_returns_empty_for_invalid_urls(tmp_path: Path) -> None:
    env_file = tmp_path / "db-invalid.env"
    write_env_file(env_file, "DATABASE_URL=sqlite:///./copier.db\n")

    s = Settings(_env_file=str(env_file))
    # Non-Postgres URLs fall back to SQLITE_DEV_URL (dev-friendly behavior)
    assert s.resolved_database_url == s.SQLITE_DEV_URL
    assert s.is_postgres is False


@pytest.mark.env
def test_repo_env_has_required_ctrader_vars() -> None:
    """Optional: validates *your* repo-root .env contains required cTrader vars.

    Run with: RUN_ENV_INTEGRATION=1 pytest -m env
    """
    if os.getenv("RUN_ENV_INTEGRATION") != "1":
        pytest.skip("Set RUN_ENV_INTEGRATION=1 to validate local .env")

    s = Settings()  # uses ENV_FILE/default repo .env
    required = [
        ("CTRADER_CLIENT_ID", s.CTRADER_CLIENT_ID),
        ("CTRADER_CLIENT_SECRET", s.CTRADER_CLIENT_SECRET),
        ("CTRADER_ACCESS_TOKEN", s.CTRADER_ACCESS_TOKEN),
        ("CTRADER_ACCOUNT_ID", s.CTRADER_ACCOUNT_ID),
        ("CTRADER_HOST_TYPE", s.CTRADER_HOST_TYPE),
    ]
    missing = [name for name, value in required if not str(value).strip()]
    assert not missing, f"Missing .env vars: {', '.join(missing)}"
