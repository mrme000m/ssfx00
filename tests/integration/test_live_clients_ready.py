from __future__ import annotations

import os
import asyncio
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from dotenv import dotenv_values

from backend.core.config import Settings
from backend.services.ctrader_executor import CTraderExecutor


def _require_live() -> None:
    if os.getenv("RUN_LIVE_INTEGRATION") != "1":
        pytest.skip("Set RUN_LIVE_INTEGRATION=1 to run live integration tests")


def _load_demo_ctrader_env() -> dict[str, str]:
    """Load cTrader credentials strictly from repo-root .env for live tests."""
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.exists():
        pytest.fail(f"Missing repo .env for cTrader live tests: {env_path}")

    values = dotenv_values(env_path)

    def _get(name: str) -> str:
        raw = values.get(name)
        if raw is None:
            return ""
        return str(raw).strip()

    out = {
        "client_id": _get("CTRADER_CLIENT_ID"),
        "client_secret": _get("CTRADER_CLIENT_SECRET"),
        "access_token": _get("CTRADER_ACCESS_TOKEN"),
        "account_id": _get("CTRADER_ACCOUNT_ID"),
        "host_type": _get("CTRADER_HOST_TYPE") or "demo",
        "test_symbol": (_get("CTRADER_TEST_SYMBOL") or "EURUSD").upper(),
    }

    missing = [
        name
        for name, value in [
            ("CTRADER_CLIENT_ID", out["client_id"]),
            ("CTRADER_CLIENT_SECRET", out["client_secret"]),
            ("CTRADER_ACCESS_TOKEN", out["access_token"]),
            ("CTRADER_ACCOUNT_ID", out["account_id"]),
        ]
        if not value
    ]
    assert not missing, f"Missing cTrader vars in repo .env: {', '.join(missing)}"

    assert out["host_type"].lower() == "demo", (
        "cTrader live integration tests are restricted to demo accounts. "
        "Set CTRADER_HOST_TYPE=demo in repo .env"
    )

    return out


@pytest.mark.live
@pytest.mark.asyncio
async def test_database_connects_and_select_1() -> None:
    _require_live()

    s = Settings()
    assert s.DATABASE_URL, "DATABASE_URL is empty"

    engine = create_async_engine(s.DATABASE_URL, echo=False)
    try:
        async with engine.connect() as conn:
            result = await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=10)
            assert result.scalar_one() == 1
    finally:
        await engine.dispose()


@pytest.mark.live
@pytest.mark.asyncio
async def test_telegram_authorized_and_get_me() -> None:
    """Requires TG_SESSION_STRING; OTP flows are not test-friendly."""
    _require_live()

    s = Settings()
    assert s.TG_API_ID, "TG_API_ID is empty"
    assert s.TG_API_HASH, "TG_API_HASH is empty"
    assert s.TG_SESSION_STRING, "TG_SESSION_STRING is empty (required for live test)"

    from telethon import TelegramClient
    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(s.TG_SESSION_STRING), int(s.TG_API_ID), s.TG_API_HASH)
    await asyncio.wait_for(client.connect(), timeout=15)
    try:
        authorized = await asyncio.wait_for(client.is_user_authorized(), timeout=10)
        assert authorized is True, "Telegram session is not authorized"

        me = await asyncio.wait_for(client.get_me(), timeout=10)
        assert me is not None
    finally:
        await client.disconnect()


@pytest.mark.live
@pytest.mark.asyncio
async def test_google_llm_api_reachable_and_returns_text() -> None:
    _require_live()

    s = Settings()

    # Prefer Vertex if configured, else fall back to API-key Gemini.
    vertex_configured = bool(
        (s.VERTEX_PROJECT_ID or "").strip()
        and (s.VERTEX_LOCATION or "").strip()
        and ((s.VERTEX_SERVICE_ACCOUNT_FILE or "").strip() or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip())
    )

    if vertex_configured:
        try:
            from google.oauth2 import service_account
            import vertexai
            from vertexai.generative_models import GenerationConfig, GenerativeModel
        except ImportError:
            pytest.skip("Vertex AI deps not installed (google-cloud-aiplatform)")

        sa_file = (s.VERTEX_SERVICE_ACCOUNT_FILE or "").strip() or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        assert sa_file, "Missing Vertex service account file path"

        credentials = service_account.Credentials.from_service_account_file(
            sa_file,
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
        )

        vertexai.init(project=s.VERTEX_PROJECT_ID, location=s.VERTEX_LOCATION, credentials=credentials)
        model_name = (s.VERTEX_MODEL or "").strip() or "gemini-2.0-flash"
        model = GenerativeModel(model_name)

        def _sync_call_vertex() -> str:
            resp = model.generate_content(
                "Return the single word: OK",
                generation_config=GenerationConfig(temperature=0.0, max_output_tokens=10),
            )
            return (resp.text or "").strip()

        loop = asyncio.get_event_loop()
        text_out = await asyncio.wait_for(loop.run_in_executor(None, _sync_call_vertex), timeout=30)
        assert text_out, "Vertex returned empty text"
        return

    if not s.GEMINI_API_KEY:
        pytest.skip("Neither Vertex nor GEMINI_API_KEY configured")

    import google.generativeai as genai

    genai.configure(api_key=s.GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-2.0-flash")

    def _sync_call_gemini() -> str:
        resp = model.generate_content("Return the single word: OK")
        return (resp.text or "").strip()

    loop = asyncio.get_event_loop()
    text_out = await asyncio.wait_for(loop.run_in_executor(None, _sync_call_gemini), timeout=20)
    assert text_out, "Gemini returned empty text"


@pytest.mark.live
@pytest.mark.asyncio
async def test_ctrader_connects_and_fetches_account_info() -> None:
    """Read-only cTrader integration test: connect + fetch account info.

    Does NOT place orders.
    """
    _require_live()

    env = _load_demo_ctrader_env()

    from ctc import CTraderClient

    client = CTraderClient(
        client_id=env["client_id"],
        client_secret=env["client_secret"],
        access_token=env["access_token"],
        account_id=int(env["account_id"]),
        host_type=env["host_type"],
        auto_model_bridge=True,
        auto_cache_updater=True,
    )

    await asyncio.wait_for(client.connect(), timeout=20)
    try:
        info = await asyncio.wait_for(client.account.get_info(refresh=True), timeout=20)
        assert info is not None
        assert getattr(info, "balance", None) is not None
        assert getattr(info, "account_id", None) in (None, int(env["account_id"]))
    finally:
        await client.disconnect()


@pytest.mark.live
@pytest.mark.asyncio
async def test_ctrader_symbol_volume_constraints_and_roundtrip() -> None:
    """Read-only cTrader integration test for symbol metadata and lot conversions."""
    _require_live()
    env = _load_demo_ctrader_env()

    from ctc import CTraderClient

    client = CTraderClient(
        client_id=env["client_id"],
        client_secret=env["client_secret"],
        access_token=env["access_token"],
        account_id=int(env["account_id"]),
        host_type=env["host_type"],
        auto_model_bridge=True,
        auto_cache_updater=True,
    )

    await asyncio.wait_for(client.connect(), timeout=20)
    try:
        symbol = env["test_symbol"]
        sym = await asyncio.wait_for(client.symbols.get_symbol(symbol), timeout=20)
        assert sym is not None, f"Symbol not found on demo account: {symbol}"

        assert getattr(sym, "lot_size_units", 0) > 0
        proto = sym.lots_to_protocol_volume(0.01)
        back = sym.protocol_volume_to_lots(proto)
        assert abs(back - 0.01) < 1e-8

        min_lots, max_lots, step_lots = sym.volume_constraints_lots()
        if min_lots is not None:
            assert min_lots > 0
        if max_lots is not None and min_lots is not None:
            assert max_lots >= min_lots
        if step_lots is not None:
            assert step_lots > 0
    finally:
        await client.disconnect()


@pytest.mark.live
@pytest.mark.asyncio
async def test_ctrader_executor_exposes_account_and_symbol_metadata() -> None:
    """Integration test for backend cTrader executor metadata methods with demo creds."""
    _require_live()
    env = _load_demo_ctrader_env()

    executor = CTraderExecutor(
        account_db_id=999001,
        client_id=env["client_id"],
        client_secret=env["client_secret"],
        access_token=env["access_token"],
        account_id=int(env["account_id"]),
        host_type=env["host_type"],
    )

    await asyncio.wait_for(executor.start(), timeout=25)
    try:
        account_info = await asyncio.wait_for(executor.get_account_info(), timeout=20)
        assert account_info.get("balance") is not None
        assert "currency" in account_info
        assert "leverage" in account_info
        assert account_info.get("free_margin") is not None
        assert account_info.get("broker_account_id") in (None, int(env["account_id"]))

        symbol_info = await asyncio.wait_for(executor.get_symbol_info(env["test_symbol"]), timeout=20)
        assert symbol_info is not None
        assert symbol_info.get("symbol") == env["test_symbol"]
        assert "min_lots" in symbol_info
        assert "step_lots" in symbol_info
        assert "base_asset_id" in symbol_info
        assert "quote_asset_id" in symbol_info
    finally:
        await asyncio.wait_for(executor.stop(), timeout=20)
