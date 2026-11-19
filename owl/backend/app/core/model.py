import os

from langchain_nvidia_ai_endpoints import ChatNVIDIA

from app.core.config import configure_environment


class ModelConfigurationError(ValueError):
    """Raised when required NVIDIA model configuration is unavailable."""


def create_chat_model() -> ChatNVIDIA:
    configure_environment()
    api_key = os.getenv("NVIDIA_API_KEY", "").strip()
    model_name = os.getenv("NVIDIA_MODEL", "").strip()
    missing = [
        name
        for name, value in (
            ("NVIDIA_API_KEY", api_key),
            ("NVIDIA_MODEL", model_name),
        )
        if not value
    ]
    if missing:
        missing_names = ", ".join(missing)
        raise ModelConfigurationError(
            f"Missing required model configuration: {missing_names}."
        )

    return ChatNVIDIA(
        model=model_name,
        nvidia_api_key=api_key,
        temperature=0,
    )