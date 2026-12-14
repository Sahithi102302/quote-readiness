"""Centralized application configuration."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    llm_base_url: str
    llm_api_key: str
    llm_model: str

    llm_context: int
    llm_temperature: float
    llm_timeout_seconds: int
    llm_max_output_tokens: int

    max_agent_steps: int

    ocr_language: str
    ocr_dpi: int

    data_dir: Path
    index_path: Path
    output_dir: Path


def load_settings() -> Settings:
    """Load and validate application settings."""

    settings = Settings(
        llm_base_url=os.environ["LLM_BASE_URL"],
        llm_api_key=os.environ["LLM_API_KEY"],
        llm_model=os.environ["LLM_MODEL"],

        llm_context=int(
            os.getenv("LLM_CONTEXT", "8192")
        ),

        llm_temperature=float(
            os.getenv("LLM_TEMPERATURE", "0")
        ),

        llm_timeout_seconds=int(
            os.getenv("LLM_TIMEOUT_SECONDS", "300")
        ),

        llm_max_output_tokens=int(
            os.getenv("LLM_MAX_OUTPUT_TOKENS", "1024")
        ),

        max_agent_steps=int(
            os.getenv("MAX_AGENT_STEPS", "20")
        ),

        ocr_language=os.getenv(
            "OCR_LANGUAGE", "eng"
        ),

        ocr_dpi=int(
            os.getenv("OCR_DPI", "250")
        ),

        data_dir=PROJECT_ROOT / os.getenv(
            "DATA_DIR", "data"
        ),

        index_path=PROJECT_ROOT / os.getenv(
            "INDEX_PATH", ".cache/evidence.sqlite3"
        ),

        output_dir=PROJECT_ROOT / os.getenv(
            "OUTPUT_DIR", "outputs"
        ),
    )

    if settings.llm_context < 2048:
        raise ValueError("Context window is too small.")

    if not 0 <= settings.llm_temperature <= 2:
        raise ValueError("Invalid model temperature.")

    if not 0 < settings.llm_max_output_tokens < settings.llm_context:
        raise ValueError("Invalid output token limit.")

    if settings.max_agent_steps <= 0:
        raise ValueError("Agent step limit must be positive.")

    if settings.llm_timeout_seconds <= 0:
        raise ValueError("Timeout must be positive.")

    return settings