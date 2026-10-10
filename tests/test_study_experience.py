"""Student workflow, permission and cancellation regressions on isolated data."""
import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import ContentDocument, ContentChunk
from app.routers import assistant


@pytest.fixture
def study():
    with TestClient(app) as client:
        headers = {}
        for role in ('student', 'teacher', 'admin'):
            reply = client.post('/api/auth/login', json={'email': f'{role}@ialp.local', 'password': role.title() + '123!'})
            headers[role] = {'Authorization': 'Bearer ' + reply.json()['token']}
        course = client.get('/api/courses', headers=headers['student']).json()[0]['id']
        chat = client.post('/api/assistant/conversations', headers=headers['student'], json={'course_id': course}).json()['id']
        yield client, headers, course, chat
        client.put('/api/assistant/preferences', headers=headers['student'], json={
            'response_style': 'balanced', 'language': 'English', 'explanation_level': 'intermediate',
            'memory_enabled': True, 'memory_notes': '', 'learning_preference': '',
        })


def test_retry_keeps_validated_questions_and_requests_only_the_missing_count(study, monkeypatch):
    from app.models import AssistantMessage
    client, headers, course, chat = study
    with SessionLocal() as db:
        row = AssistantMessage(user_id=2, course_id=course, conversation_id=chat, role='assistant', content='Partial quiz',
            tool_slug='quiz-generator', result={'questions': [{'id': 'q1', 'prompt': 'Which matrix projects coordinates?', 'answer': 'Camera'}],
                'grounded': True, 'partial': True, 'requested_count': 3})
        # Resolve the authenticated owner instead of assuming seed IDs.
        row.user_id = client.get('/api/auth/me', headers=headers['student']).json()['id']
        db.add(row); db.commit(); db.refresh(row); ident = row.id
    captured = []
    async def infer(slug, payload, user, db):
        captured.append(payload.input)
        return {'source': 'test', 'result': {'questions': [
            {'id': 'q2', 'prompt': 'What is the focal length?', 'answer': 'Distance'},
            {'id': 'q3', 'prompt': 'What does a homography map?', 'answer': 'Points'},
        ], 'grounded': True}}
    monkeypatch.setattr(assistant, 'execute_tool', infer)
    payload = {'course_id': course, 'conversation_id': chat, 'prompt': '/quiz Complete the remaining questions', 'retry_message_id': ident}
    reply = client.post('/api/assistant/messages', headers=headers['student'], json=payload)
    assert reply.status_code == 200, reply.text
    assert captured[-1].get('question_count') == 2
    assert captured[-1].get('exclude_prompts') == ['Which matrix projects coordinates?']
    assert len(reply.json()['result']['questions']) == 3
    assert reply.json()['result']['partial'] is False
    assert client.post('/api/assistant/messages', headers=headers['teacher'], json=payload).status_code == 404


def test_translated_partial_retry_uses_original_stems_and_preserves_answer_type(study, monkeypatch):
    from app.models import AssistantMessage
    client, headers, course, chat = study
    original = {'questions': [{'id': 'q1', 'type': 'short_answer', 'prompt': 'What do cameras project?', 'answer': 'Coordinates'}], 'grounded': True}
    translated = {**original, 'questions': [{**original['questions'][0], 'prompt': 'ماذا تسقط الكاميرات؟', 'answer': 'الإحداثيات'}],
        'presentation_original': original, 'presentation_language': 'Arabic', 'requested_count': 2, 'partial': True}
    with SessionLocal() as db:
        row = AssistantMessage(user_id=client.get('/api/auth/me', headers=headers['student']).json()['id'],
            course_id=course, conversation_id=chat, role='assistant', content='Partial quiz', tool_slug='quiz-generator', result=translated)
        db.add(row); db.commit(); db.refresh(row); ident = row.id
    captured = []
    async def infer(slug, payload, user, db):
        captured.append(payload.input)
        return {'source': 'test', 'result': {'grounded': True, 'questions': [{'id': 'q2', 'type': 'short_answer', 'prompt': 'What does a homography map?', 'answer': 'Points'}]}}
    monkeypatch.setattr(assistant, 'execute_tool', infer)
    response = client.post('/api/assistant/messages', headers=headers['student'], json={
        'course_id': course, 'conversation_id': chat, 'prompt': '/quiz Retry', 'retry_message_id': ident})
    assert response.status_code == 200, response.text
    assert captured[-1]['question_types'] == ['short_answer']
    assert captured[-1]['exclude_prompts'] == ['What do cameras project?']
    assert response.json()['result']['questions'][0]['prompt'] == translated['questions'][0]['prompt']


def test_fragmentary_slide_summary_is_not_accepted_as_clear_explanation():
    from ai_services import model_tasks
    readable = getattr(model_tasks, 'summary_is_readable', None)
    assert callable(readable), 'Summary readability validation is missing'
    assert not readable('The previous camera matrix is for homogeneous 3D coordinates. The following is the standard camera matrix we saw.')
    assert readable('A camera matrix projects three-dimensional points into image coordinates. Intrinsic parameters describe the camera, while extrinsic parameters relate its position to the world coordinate system.')


def test_coordinate_transform_roles_cannot_be_reversed_despite_shared_keywords():
    from ai_services.model_tasks import _supported_claim
    source = 'Extrinsic parameters transform world coordinates into camera coordinates. Intrinsic parameters transform camera coordinates into image coordinates.'
    assert _supported_claim('Intrinsic parameters transform camera coordinates into image coordinates.', source)
    assert not _supported_claim('Intrinsic parameters transform image coordinates into camera coordinates.', source)
    assert not _supported_claim('Intrinsic parameters describe image-to-image transformation.', source)
    assert not _supported_claim('Extrinsic parameters transform camera coordinates into world coordinates.', source)


def test_language_and_level_are_saved_and_used_without_inferred_personality(study, monkeypatch):
    client, headers, course, chat = study
    response = client.put('/api/assistant/preferences', headers=headers['student'], json={
        'response_style': 'concise', 'language': 'Arabic', 'explanation_level': 'beginner', 'memory_enabled': False,
    })
    assert response.json().get('language') == 'Arabic'
    assert response.json().get('explanation_level') == 'beginner'
    captured = []
    async def infer(slug, payload, user, db):
        captured.append(payload.input)
        return {'source': 'test', 'result': {'answer': 'A grounded answer.'}}
    monkeypatch.setattr(assistant, 'execute_tool', infer)
    result = client.post('/api/assistant/messages', headers=headers['student'], json={
        'course_id': course, 'conversation_id': chat, 'prompt': 'Explain cameras',
    })
    assert result.status_code == 200
    assert 'Arabic' in captured[-1]['learning_preference']
    assert 'beginner' in captured[-1]['learning_preference']
    assert client.get('/api/assistant/preferences', headers=headers['teacher']).json().get('language') == 'English'


def test_selected_lecture_is_the_only_evidence_and_other_users_cannot_change_it(study, monkeypatch):
    client, headers, course, chat = study
    with SessionLocal() as db:
        ids = []
        for name, text in [('chosen.txt', 'Camera projection maps world coordinates to pixels.'), ('unrelated.txt', 'Unrelated lecture evidence.')]:
            document = ContentDocument(course_id=course, uploaded_by_id=1, original_name=name, status='ready')
            db.add(document); db.flush(); ids.append(document.id)
            db.add(ContentChunk(course_id=course, document_id=document.id, ordinal=0, text=text, char_count=len(text)))
        db.commit()
    path = f'/api/assistant/conversations/{chat}/context'
    response = client.patch(path, headers=headers['student'], json={'document_ids': [ids[0]]})
    assert response.status_code == 200, response.text
    assert client.patch(path, headers=headers['teacher'], json={'document_ids': [ids[1]]}).status_code == 404
    assert client.patch(path, headers=headers['student'], json={'document_ids': [999999]}).status_code == 404
    captured = []
    async def infer(slug, payload, user, db):
        captured.append(payload.input)
        return {'source': 'test', 'result': {'summary': 'Projection maps coordinates to pixels.'}}
    monkeypatch.setattr(assistant, 'execute_tool', infer)
    reply = client.post('/api/assistant/messages', headers=headers['student'], json={
        'course_id': course, 'conversation_id': chat, 'prompt': '/summary Explain this lecture',
    })
    assert reply.status_code == 200, reply.text
    assert [item['name'] for item in captured[-1]['documents']] == ['chosen.txt']
    context = client.get(f'/api/assistant/context?course_id={course}&conversation_id={chat}', headers=headers['student']).json()
    assert context['selected_document_ids'] == [ids[0]]


def test_cancelling_owned_work_prevents_late_answer_and_preserves_other_users(study, monkeypatch):
    client, headers, course, chat = study
    async def infer(slug, payload, user, db):
        await asyncio.sleep(.6)
        return {'source': 'test', 'result': {'answer': 'Must not be saved after cancellation.'}}
    monkeypatch.setattr(assistant, 'execute_tool', infer)
    task = client.post('/api/web/tasks/assistant', headers=headers['student'], json={
        'course_id': course, 'conversation_id': chat, 'prompt': 'Explain camera projections',
    }).json()['task_id']
    path = f'/api/web/tasks/{task}'
    assert client.post(path + '/cancel', headers=headers['teacher']).status_code == 404
    response = client.post(path + '/cancel', headers=headers['student'])
    assert response.status_code == 200, response.text
    for _ in range(100):
        status = client.get(path, headers=headers['student']).json()
        if status['status'] == 'cancelled': break
        time.sleep(.02)
    assert status['status'] == 'cancelled', status
    assert status['result'] is None
    messages = client.get(f'/api/assistant/messages?course_id={course}&conversation_id={chat}', headers=headers['student']).json()
    assert not messages


def test_material_reading_status_is_not_lost_on_reload(study):
    client, headers, course, chat = study
    response = client.post(f'/api/courses/{course}/materials', headers=headers['teacher'],
        files={'file': ('clear.txt', b'A camera maps three dimensional coordinates to image pixels.', 'text/plain')})
    assert response.status_code == 201, response.text
    ident = response.json()['id']
    saved = next(item for item in client.get(f'/api/courses/{course}/materials', headers=headers['student']).json() if item['id'] == ident)
    assert saved.get('visual_status') == 'not_needed'
    assert saved.get('extracted_characters', 0) > 0


def test_recent_lecture_visits_are_private_and_durable(study):
    client, headers, course, chat = study
    with SessionLocal() as db:
        document = ContentDocument(course_id=course, uploaded_by_id=1, original_name='recent.txt', status='ready')
        db.add(document); db.commit(); db.refresh(document); ident = document.id
    visited = client.post(f'/api/courses/{course}/materials/{ident}/visit', headers=headers['student'])
    assert visited.status_code == 200, visited.text
    home = client.get('/api/dashboard/study', headers=headers['student']).json()
    assert home['recent_lectures'][0]['id'] == ident
    assert not client.get('/api/dashboard/study', headers=headers['teacher']).json()['recent_lectures']
    assert client.post(f'/api/courses/{course}/materials/999999/visit', headers=headers['student']).status_code == 404
