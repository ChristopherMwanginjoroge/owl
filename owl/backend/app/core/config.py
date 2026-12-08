from pathlib import Path
import os
import re

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def configure_environment() -> None:
    env_file = BACKEND_ROOT / ".env"
    load_dotenv(env_file)


def get_trusted_memory_user_id() -> str:
    """Resolve the single-user identity from server configuration, never request data."""
    user_id = os.getenv("PERSONAL_MEMORY_USER_ID")
    app_env = os.getenv("APP_ENV", "development").lower()
    if user_id is None and app_env == "development":
        user_id = "local-development-user"
    if user_id is None or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id) is None:
        raise RuntimeError(
            "PERSONAL_MEMORY_USER_ID must be configured as a safe server-side identity."
        )
    return user_id


def get_memory_database_path() -> Path:
    configured_path = os.getenv("PERSONAL_MEMORY_DB_PATH")
    if configured_path:
        return Path(configured_path).expanduser().resolve()
    return BACKEND_ROOT / "data" / "personal-signal-memory.sqlite3"


def get_checkpoint_database_path() -> Path:
    configured_path = os.getenv("AGENT_CHECKPOINT_DB_PATH")
    if configured_path:
        return Path(configured_path).expanduser().resolve()
    return BACKEND_ROOT / "data" / "agent-checkpoints.sqlite3"


def get_artifact_directory() -> Path:
    configured_path = os.getenv("AGENT_ARTIFACT_DIR")
    if configured_path:
        return Path(configured_path).expanduser().resolve()
    return BACKEND_ROOT / "artifacts"


def get_cors_allowed_origins() -> list[str]:
    configured = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
    if not configured:
        return []
    origins = [origin.strip().rstrip("/") for origin in configured.split(",") if origin.strip()]
    if "*" in origins:
        raise RuntimeError("CORS_ALLOWED_ORIGINS may not contain '*' in this deployment.")
    for origin in origins:
        if not origin.startswith(("https://", "http://localhost:", "http://127.0.0.1:")):
            raise RuntimeError("CORS origins must use https or explicit localhost http URLs.")
    return origins


def get_log_level() -> str:
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise RuntimeError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL.")
    return level