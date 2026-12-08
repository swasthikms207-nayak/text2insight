import os
from typing import Optional
from fastapi import APIRouter, Query
from ..engine.generator import check_ollama_health

router = APIRouter(prefix="/api/llm", tags=["llm"])

@router.get("/local-status")
def get_local_ollama_status(base_url: Optional[str] = Query(default=None)):
    """Checks if local Ollama instance is reachable and whether the configured model is installed."""
    status = check_ollama_health(base_url=base_url)
    return {
        "online": status["reachable"],
        "host": status["host"],
        "model": status["model"],
        "model_installed": status["model_installed"],
        "message": status["message"],
        "models": status["installed_models"],
    }


@router.get("/server-config")
def get_server_llm_config():
    """Returns server-level pre-configured LLM provider availability."""
    groq_ready = bool(os.getenv("GROQ_API_KEY", ""))
    gemini_ready = bool(os.getenv("GEMINI_API_KEY", ""))
    return {
        "groq_configured": groq_ready,
        "gemini_configured": gemini_ready,
        "default_provider": "groq",
        "default_model": "openai/gpt-oss-120b"
    }
