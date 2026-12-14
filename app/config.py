"""Application settings loaded from environment variables (.env)."""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from app.llm import LLMConfig

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class Settings:
    """Runtime settings. The API key is never included in public_config()."""

    gemini_api_key: str
    llm_model: str
    allowed_hosts: tuple[str, ...]
    runner_timeout_sec: int
    test_timeout_sec: int
    browser_slowmo_ms: int
    browser_hold_ms: int
    test_slowmo_ms: int
    runner_sandbox: bool
    storage_dir: Path
    runs_dir: Path
    test_runs_dir: Path
    db_path: Path

    def llm_config(self) -> LLMConfig:
        return LLMConfig(provider="gemini", model_name=self.llm_model)

    def api_key_configured(self) -> bool:
        return bool(self.gemini_api_key) and self.gemini_api_key != "your_free_tier_gemini_api_key_here"

    def public_config(self) -> dict:
        """Safe settings for the UI and for exported evidence (no secrets)."""
        return {
            "provider": "Google Gemini REST API (free tier)",
            "configured_model": self.llm_model,
            "api_key_configured": self.api_key_configured(),
            "allowed_hosts": list(self.allowed_hosts),
            "runner_timeout_sec": self.runner_timeout_sec,
            "test_timeout_sec": self.test_timeout_sec,
            "browser_slowmo_ms": self.browser_slowmo_ms,
            "test_slowmo_ms": self.test_slowmo_ms,
            "isolation_mode": (
                "Separate Python process (shell=False, secret-free env, own run folder, timeout)"
                + (" inside a Windows OS sandbox (low integrity level: writes only to its run folder,"
                   " cannot read .env or storage; Job object: memory and process caps, killed on exit)"
                   if self.runner_sandbox else "; OS sandbox switched off (RUNNER_SANDBOX=0)")
            ),
            "runtime_environment": {
                "os": f"{platform.system()} {platform.release()}",
                "python_version": platform.python_version(),
            },
        }


def load_settings() -> Settings:
    """Read .env (if present) and the OS environment."""
    load_dotenv(PROJECT_ROOT / ".env", override=True)

    raw_hosts = os.getenv("ALLOWED_HOSTS", "").strip()
    allowed_hosts = tuple(h.strip().lower() for h in raw_hosts.split(",") if h.strip())
    storage_dir = PROJECT_ROOT / "storage"

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        llm_model=os.getenv("LLM_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        allowed_hosts=allowed_hosts,
        runner_timeout_sec=int(os.getenv("RUNNER_TIMEOUT_SEC", "60")),
        test_timeout_sec=int(os.getenv("TEST_TIMEOUT_SEC", "180")),
        browser_slowmo_ms=int(os.getenv("BROWSER_SLOWMO_MS", "0")),
        browser_hold_ms=int(os.getenv("BROWSER_HOLD_MS", "1200")),
        test_slowmo_ms=int(os.getenv("TEST_SLOWMO_MS", "300")),
        runner_sandbox=os.getenv("RUNNER_SANDBOX", "1").strip() != "0",
        storage_dir=storage_dir,
        runs_dir=storage_dir / "runs",
        test_runs_dir=storage_dir / "test_runs",
        db_path=storage_dir / "assistant.db",
    )
