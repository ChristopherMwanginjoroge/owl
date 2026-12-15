import os
from functools import lru_cache

from langchain_nvidia_ai_endpoints import ChatNVIDIA
from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import configure_environment


class ModelConfigurationError(ValueError):
    """Raised when the selected model configuration is unavailable."""


@lru_cache(maxsize=1)
def create_chat_model() -> BaseChatModel:
    configure_environment()
    provider = os.getenv("MODEL_PROVIDER", "nvidia").strip().lower()
    if provider == "ollama":
        model_name = os.getenv("OLLAMA_MODEL", "").strip()
        if not model_name:
            raise ModelConfigurationError("OLLAMA_MODEL must be configured.")
        from langchain_ollama import ChatOllama

        base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip()
        if not base_url:
            raise ModelConfigurationError("OLLAMA_BASE_URL must not be empty.")
        return ChatOllama(model=model_name, base_url=base_url, temperature=0, reasoning=False)
    if provider != "nvidia":
        raise ModelConfigurationError("MODEL_PROVIDER must be nvidia or ollama.")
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