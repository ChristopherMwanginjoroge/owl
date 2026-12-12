import os
from functools import lru_cache

from langchain_nvidia_ai_endpoints import ChatNVIDIA

from app.core.config import configure_environment


class ModelConfigurationError(ValueError):
    """Raised when required NVIDIA model configuration is unavailable."""


@lru_cache(maxsize=1)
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

    structured_output_models = {
        "nvidia/nemotron-3.5-bolt-e4b",
    }

    try:
        available_models = ChatNVIDIA.get_available_models()
    except Exception as error:
        raise ModelConfigurationError(
            "Unable to verify NVIDIA model tool-calling support. Check the API key and connectivity."
        ) from error

    model_info = next(
        (available for available in available_models if available.id == model_name),
        None,
    )
    if model_info is None:
        if model_name not in structured_output_models:
            raise ModelConfigurationError(
                "NVIDIA_MODEL is not present in the available NVIDIA chat model catalog."
            )
    elif not model_info.supports_tools and model_name not in structured_output_models:
        raise ModelConfigurationError(
            "NVIDIA_MODEL does not advertise tool-calling support."
        )

    return ChatNVIDIA(
        model=model_name,
        nvidia_api_key=api_key,
        temperature=0,
    )