import os

from .models import LLMPreference, Role

LLM_TOOLS = frozenset({"quiz-generator", "automated-grader", "slide-summarizer", "tutoring-chatbot"})


def get_llm_preference(user, db) -> dict:
    from .cloud_ai import gemini_configuration, can_manage_gemini, personal_mode
    configuration = gemini_configuration(db)
    owner = personal_mode() or (getattr(user, "role", None) == Role.ADMIN and can_manage_gemini(user))
    if configuration.enabled:
        return {"provider": "gemini", "model": configuration.text_model, "locked": not owner, "managed": True}
    from ai_services.llamacpp_backend import llamacpp_enabled, llamacpp_model
    if llamacpp_enabled():
        # The PC runs exactly one llama.cpp model; everyone uses it.
        return {"provider": "ollama", "model": llamacpp_model(), "locked": True, "managed": True, "engine": "llamacpp"}
    from .deployment_role import is_ai
    if is_ai():
        # Hosted website: the PC decides the model; no per-account choice.
        local_model = os.getenv("IALP_LOCAL_TEXT_MODEL", "").strip()
        return ({"provider": "ollama", "model": local_model, "locked": True, "managed": True} if local_model
                else {"provider": "qwen", "model": "", "locked": True, "managed": True})
    record = db.get(LLMPreference, user.id) if db is not None else None
    if owner and record:
        return {"provider": record.provider, "model": record.model, "locked": False}
    if personal_mode():
        return {"provider":"ollama","model":os.getenv("IALP_DEFAULT_TEXT_MODEL", "qwen3.5:4b"),"locked":False}
    local_model = os.getenv("IALP_LOCAL_TEXT_MODEL", "").strip()
    if local_model:
        return {"provider": "ollama", "model": local_model, "locked": not owner}
    return {"provider": record.provider, "model": record.model} if record else {"provider": "qwen", "model": ""}
