"""Presentation must not change accepted factual output or MCQ answer mapping."""
import copy
import threading

import pytest


def quiz():
    return {'grounded': True, 'questions': [{'id': 'q1', 'type': 'mcq', 'prompt': 'What does a camera matrix project?',
        'options': ['World coordinates', 'Sound', 'Time', 'Temperature'], 'answer': 'World coordinates',
        'rationale': 'A camera matrix projects world coordinates.', 'evidence_excerpt': 'A camera matrix projects world coordinates.',
        'source_refs': ['lecture.txt']}], 'sources': ['lecture.txt']}


def test_arabic_translation_preserves_evidence_original_and_correct_option():
    from ai_services.presentation import translate_arabic
    original = quiz(); before = copy.deepcopy(original)
    translations = ['ماذا تسقط مصفوفة الكاميرا؟', 'تسقط مصفوفة الكاميرا إحداثيات العالم.', 'إحداثيات العالم', 'الصوت', 'الزمن', 'درجة الحرارة']
    back = [original['questions'][0]['prompt'], original['questions'][0]['rationale'], *original['questions'][0]['options']]
    class Backend:
        def generate_json(self, **kwargs):
            return {'translations': translations, 'back_translations': back}
    result = translate_arabic(original, Backend())
    assert original == before
    assert result['questions'][0]['answer'] == result['questions'][0]['options'][0]
    assert result['questions'][0]['evidence_excerpt'] == before['questions'][0]['evidence_excerpt']
    assert result['questions'][0]['source_refs'] == ['lecture.txt']
    assert result['presentation_original'] == before
    assert result['presentation_language'] == 'Arabic'


@pytest.mark.parametrize('response', [
    {'translations': ['غير صحيح'], 'back_translations': ['Incorrect']},
    {'translations': ['مصفوفة 99'], 'back_translations': ['A camera matrix has 99 coordinates.']},
])
def test_unchecked_translation_returns_accepted_original_with_honest_notice(response):
    from ai_services.presentation import translate_arabic
    class Backend:
        def generate_json(self, **kwargs): return response
    original = {'summary': 'A camera matrix projects world coordinates.', 'sources': ['lecture.txt'], 'grounded': True}
    result = translate_arabic(original, Backend())
    assert result['summary'] == original['summary']
    assert result['presentation_language'] == 'English'
    assert 'translation' in result['notice'].lower()
    assert 'presentation_original' not in result


def test_cancelled_generation_never_starts_another_gpu_call(monkeypatch):
    from app.ai_progress import cancel_signal, RequestCancelled
    from ai_services.ollama_backend import OllamaBackend
    signal = threading.Event(); signal.set(); token = cancel_signal.set(signal)
    try:
        with pytest.raises(RequestCancelled):
            OllamaBackend('test').generate_json(system_prompt='system', user_prompt='question')
    finally: cancel_signal.reset(token)
