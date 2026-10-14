"""Deterministic chat intent/command routing, independent of API persistence.

Routing chooses a candidate tool, not permission to execute it. Endpoint guards
still enforce course scope and tool access before any work is submitted.
"""
from __future__ import annotations

import re

from fastapi import HTTPException

from .models import Role

CHAT_COMMANDS = {
    "quiz": "quiz-generator", "quiz-generator": "quiz-generator", "mcq": "quiz-generator", "mcqs": "quiz-generator",
    "summary": "slide-summarizer", "summarize": "slide-summarizer", "slide-summarizer": "slide-summarizer", "slides": "slide-summarizer",
    "tutor": "tutoring-chatbot", "ask": "tutoring-chatbot", "tutoring-chatbot": "tutoring-chatbot",
}
DEDICATED_COMMANDS = frozenset({"grader", "automated-grader", "originality", "plagiarism-detector", "engagement", "engagement-detector", "dropout", "dropout-predictor", "path", "path-recommender", "adaptive", "adaptive-difficulty"})


def parse_tool_command(prompt: str) -> tuple[str | None, str]:
    """A leading slash explicitly selects a chat tool; other slashes are ordinary text."""
    stripped = prompt.strip()
    if not stripped.startswith("/"):
        return None, stripped
    match = re.match(r"^/([a-z][a-z0-9-]*)(?:\s+|$)", stripped, re.I)
    command = match.group(1).casefold() if match else ""
    if command in DEDICATED_COMMANDS:
        raise HTTPException(422, f"/{command} uses the dedicated controls below the chat; it cannot run as a chat command.")
    slug = CHAT_COMMANDS.get(command)
    if slug is None:
        raise HTTPException(422, "Unknown chat command. Use /quiz, /summary, or /tutor, or remove the leading slash for automatic selection.")
    request = stripped[match.end():].strip()
    if not request:
        request = {
            "quiz-generator": "Make 5 MCQs based on the course lecture material",
            "slide-summarizer": "Summarize the course lecture material",
        }.get(slug, "")
    if not request:
        raise HTTPException(422, "Add a question after /tutor.")
    return slug, request


def route_tools(prompt: str, role: Role) -> list[str]:
    selected, prompt = parse_tool_command(prompt)
    if selected:
        return [selected]
    text = prompt.casefold()
    wants_summary = bool(re.search(r"\b(?:summari[sz]e|summary|study cards|key points|condense)\b", text))
    wants_quiz = bool(re.search(r"\b(?:quiz|mcqs?|multiple.choice|practice questions|generate questions|create questions|make questions)\b", text))
    selected = []
    if wants_summary:
        selected.append("slide-summarizer")
    if wants_quiz and role in {Role.ADMIN, Role.TEACHER, Role.STUDENT}:
        selected.append("quiz-generator")
    return selected or ["tutoring-chatbot"]


def route_prompt(prompt: str, role: Role) -> str:
    """Retain the single-tool helper for callers that need just the first route."""
    return route_tools(prompt, role)[0]
