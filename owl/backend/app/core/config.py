from pathlib import Path

from dotenv import load_dotenv


def configure_environment() -> None:
    env_file = Path(__file__).resolve().parents[2] / ".env"
    load_dotenv(env_file)