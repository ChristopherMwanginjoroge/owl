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
    if user_id is None and os.getenv("APP_ENV", "development").lower() == "development":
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