"""Opt-in real-model validation against the isolated study test server only."""
import json
import time
from pathlib import Path

import httpx


def main():
    report = {'checks': []}
    with httpx.Client(base_url='http://127.0.0.1:8896', timeout=240, trust_env=False) as client:
        login = client.post('/api/auth/login', json={'email': 'student@ialp.local', 'password': 'Student123!'})
        login.raise_for_status(); client.headers['Authorization'] = 'Bearer ' + login.json()['token']
        course = client.get('/api/courses').json()[0]['id']
        materials = client.get(f'/api/courses/{course}/materials').json()
        document = next(item for item in reversed(materials) if item['name'] == 'Camera principles.txt')
        try:
            for language in ('English', 'Arabic'):
                client.put('/api/assistant/preferences', json={'language': language, 'explanation_level': 'beginner', 'response_style': 'concise'}).raise_for_status()
                chat = client.post('/api/assistant/conversations', json={'course_id': course}).json()['id']
                client.patch(f'/api/assistant/conversations/{chat}/context', json={'document_ids': [document['id']]}).raise_for_status()
                started = time.monotonic()
                response = client.post('/api/assistant/messages', json={'course_id': course, 'conversation_id': chat,
                    'prompt': '/summary Summarize the main camera concepts with short complete sentences'})
                record = {'language': language, 'seconds': round(time.monotonic() - started, 2), 'http_status': response.status_code, 'response': response.json()}
                report['checks'].append(record)
                response.raise_for_status()
                result = response.json()['result']
                assert result['grounded'] and result['key_point_sources']
                if language == 'Arabic':
                    assert result.get('presentation_language') == 'Arabic', result.get('notice')
                    assert result['key_point_sources'] == result['presentation_original']['key_point_sources']
                print(language, 'grounded summary passed;', record['seconds'], 'seconds', flush=True)
        finally:
            client.put('/api/assistant/preferences', json={'language': 'English', 'explanation_level': 'intermediate', 'response_style': 'balanced'})
            Path('output/study-real-preferences-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__': main()
