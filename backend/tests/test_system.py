import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.routers import ask as ask_router
from app.services import jobs, rate_limit

client = TestClient(app)


def test_ping_response_shape_and_cache_control():
    response = client.get('/api/ping')

    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'ok'
    assert body['server_time'].endswith('Z')
    assert response.headers['cache-control'] == 'no-store'

    head = client.head('/api/ping')
    assert head.status_code == 200
    assert head.headers['cache-control'] == 'no-store'


def test_home_content_includes_three_service_topics():
    response = client.get('/api/home-content?lang=en')

    assert response.status_code == 200
    body = response.json()
    assert [topic['title'] for topic in body['service_topics']] == [
        'Sanitary permit',
        'Business permit',
        'PWD ID',
    ]


def test_health_and_ping_report_model_ready(monkeypatch):
    import app.main as app_main
    from app.routers import system as system_router

    rate_limit._requests.clear()

    class FakeHealthQuery:
        def select(self, columns):
            return self

        def limit(self, count):
            return self

        def execute(self):
            return None

    monkeypatch.setattr(
        app_main,
        'supabase',
        SimpleNamespace(table=lambda name: FakeHealthQuery()),
    )
    monkeypatch.setattr(app_main, 'model_ready', lambda: False)
    monkeypatch.setattr(system_router, 'model_ready', lambda: False)

    health = client.get('/health')
    ping = client.get('/api/ping')
    assert health.status_code == 200
    assert health.json()['model_ready'] is False
    assert ping.json()['model_ready'] is False

    monkeypatch.setattr(app_main, 'model_ready', lambda: True)
    monkeypatch.setattr(system_router, 'model_ready', lambda: True)

    assert client.get('/health').json()['model_ready'] is True
    assert client.get('/api/ping').json()['model_ready'] is True


async def _fake_create_job(**kwargs):
    return SimpleNamespace(
        id='job-id',
        thread_id=kwargs.get('thread_id') or 'thread-id',
        turn_number=kwargs.get('turn_number') or 1,
    )


async def _fake_run_job(job_id):
    return None


def test_ping_rate_limit_is_separate_from_ask_limit(monkeypatch):
    rate_limit._requests.clear()
    monkeypatch.setattr(
        ask_router,
        'create_job',
        lambda *args, **kwargs: _fake_create_job(**kwargs),
    )
    monkeypatch.setattr(ask_router, 'run_job', _fake_run_job)

    for _ in range(60):
        assert client.get('/api/ping').status_code == 200
    assert client.get('/api/ping').status_code == 429

    response = client.post(
        '/api/ask',
        json={'question': 'What can I ask?', 'ui_language': 'en'},
    )
    assert response.status_code == 202
    assert ('ask', 'testclient') in rate_limit._requests
    assert len(rate_limit._requests[('ping', 'testclient')]) == 60


def test_malformed_client_request_id_returns_422():
    response = client.post(
        '/api/ask',
        json={
            'question': 'What can I ask?',
            'ui_language': 'en',
            'client_request_id': 'not-a-uuid',
        },
    )

    assert response.status_code == 422


def test_privacy_and_empty_question_checks_still_work():
    empty = client.post('/api/ask', json={'question': '   ', 'ui_language': 'en'})
    assert empty.status_code == 422

    private = client.post(
        '/api/ask',
        json={'question': 'My email is test@example.com', 'ui_language': 'en'},
    )
    assert private.status_code == 400


def test_idempotent_job_creation_same_key_runs_once(monkeypatch):
    jobs._jobs.clear()
    jobs._idempotency.clear()
    rate_limit._requests.clear()
    runs = []

    async def fake_run_job(job_id):
        runs.append(job_id)

    monkeypatch.setattr(ask_router, 'run_job', fake_run_job)
    payload = {
        'question': 'What can I ask?',
        'ui_language': 'en',
        'client_request_id': '11111111-1111-1111-1111-111111111111',
    }

    first = client.post('/api/ask', json=payload)
    second = client.post('/api/ask', json=payload)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()['job_id'] == second.json()['job_id']
    assert len(runs) == 1
    assert len(jobs._jobs) == 1


def test_concurrent_idempotent_requests_run_once(monkeypatch):
    jobs._jobs.clear()
    jobs._idempotency.clear()
    rate_limit._requests.clear()
    runs = []

    async def fake_run_job(job_id):
        runs.append(job_id)

    monkeypatch.setattr(ask_router, 'run_job', fake_run_job)
    payload = {
        'question': 'What can I ask?',
        'ui_language': 'en',
        'client_request_id': '22222222-2222-2222-2222-222222222222',
    }

    async def post_many():
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url='http://testclient',
        ) as async_client:
            return await asyncio.gather(
                *(async_client.post('/api/ask', json=payload) for _ in range(5))
            )

    responses = asyncio.run(post_many())

    assert all(response.status_code == 202 for response in responses)
    job_ids = {response.json()['job_id'] for response in responses}
    assert len(job_ids) == 1
    assert runs == list(job_ids)
    assert sum(
        len(timestamps)
        for (bucket_name, _), timestamps in rate_limit._requests.items()
        if bucket_name == 'ask'
    ) == 5


def test_idempotent_job_creation_different_key_and_expiry():
    jobs._jobs.clear()
    jobs._idempotency.clear()

    first = asyncio.run(jobs.create_job('First?', "en", 'client', 'key-1'))
    second = asyncio.run(jobs.create_job('Second?', "en", 'client', 'key-2'))
    assert first.id != second.id

    key = jobs.idempotency_key('client', 'key-1')
    jobs._idempotency[key] = (
        first.id,
        datetime.now(timezone.utc) - timedelta(seconds=jobs.TTL_SECONDS + 1),
    )

    assert asyncio.run(jobs.get_idempotent_job('client', 'key-1')) is None
    third = asyncio.run(jobs.create_job('Third?', "en", 'client', 'key-1'))
    assert third.id != first.id
