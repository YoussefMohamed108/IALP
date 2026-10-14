"""Request-local retention policy; never toggle a global env var during inference."""
from contextvars import ContextVar
import os

temporary_evidence = ContextVar("temporary_evidence", default=False)


def retain_ai_attachments():
    return os.getenv("IALP_RETAIN_AI_ATTACHMENTS", "0") == "1"
