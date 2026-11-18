import asyncio
from uuid import UUID

import httpx
import pytest

from app.config.setting import settings
from app.core.exceptions import CustomException
from app.plugin.module_xinlan.integration.incremental_sync import IncrementalSyncService as Service

RUN_ID = '2a7700ca-4256-4b98-95f9-93ba1df7eb21'


@pytest.fixture
def upstream(monkeypatch):
    original = httpx.AsyncClient
    monkeypatch.setattr(settings, 'XINLAN_SYNC_HOOK_URL', 'http://node-red/hooks/aps-migrate')
    monkeypatch.setattr(settings, 'XINLAN_SYNC_HOOK_TOKEN', 'test-server-secret')

    def install(handler):
        def client(**kwargs):
            return original(**kwargs, transport=httpx.MockTransport(handler))
        monkeypatch.setattr(httpx, 'AsyncClient', client)
    return install


def test_start_accepted_and_existing_task(upstream):
    for code in (202, 409):
        def handler(req):
            assert req.method == 'POST'
            assert req.headers['x-aps-migrate-key'] == 'test-server-secret'
            assert 'operator_id' in req.read().decode()
            return httpx.Response(code, json={'ok': True, 'run': {'run_id': RUN_ID, 'status': 'RUNNING', 'secret': 'hidden'}})
        upstream(handler)
        assert asyncio.run(Service.start(1)) == {'run_id': RUN_ID, 'status': 'RUNNING'}


@pytest.mark.parametrize('status', ['QUEUED', 'RUNNING', 'SUCCESS', 'FAILED'])
def test_status(upstream, status):
    def handler(req):
        assert req.method == 'GET' and req.url.path.endswith(RUN_ID)
        return httpx.Response(200, json={'ok': True, 'run': {'run_id': RUN_ID, 'status': status}})
    upstream(handler)
    assert asyncio.run(Service.status(UUID(RUN_ID)))['status'] == status


@pytest.mark.parametrize('code,expected', [(401, 502), (403, 502), (404, 404), (503, 503), (500, 502), (302, 502)])
def test_upstream_errors_are_not_success(upstream, code, expected):
    upstream(lambda _: httpx.Response(code, json={'ok': False, 'message': 'sensitive-upstream-detail'}))
    with pytest.raises(CustomException) as exc:
        asyncio.run(Service.start(1))
    assert exc.value.status_code == expected
    assert 'sensitive-upstream-detail' not in exc.value.msg


@pytest.mark.parametrize('body', [{'ok': True, 'accepted': True}, {'ok': True, 'skipped': True}, [], {'ok': True, 'run': {'run_id': 'invalid', 'status': 'SUCCESS'}}])
def test_old_or_invalid_hook_contract_is_rejected(upstream, body):
    upstream(lambda _: httpx.Response(200, json=body))
    with pytest.raises(CustomException) as exc:
        asyncio.run(Service.start(1))
    assert exc.value.status_code == 502


def test_timeout_is_not_retried_and_preserves_job_id(upstream):
    calls = []
    def handler(req):
        calls.append(req)
        raise httpx.ReadTimeout('timeout', request=req)
    upstream(handler)
    with pytest.raises(CustomException) as exc:
        asyncio.run(Service.start(1))
    assert len(calls) == 1
    assert exc.value.status_code == 504
    UUID(exc.value.data['run_id'])


def test_missing_configuration_never_sends_http(upstream, monkeypatch):
    upstream(lambda _: pytest.fail('must not connect'))
    monkeypatch.setattr(settings, 'XINLAN_SYNC_HOOK_TOKEN', '')
    with pytest.raises(CustomException) as exc:
        asyncio.run(Service.start(1))
    assert exc.value.status_code == 503


def test_wrong_job_is_rejected(upstream):
    upstream(lambda _: httpx.Response(200, json={'ok': True, 'run': {'run_id': '1a7700ca-4256-4b98-95f9-93ba1df7eb21', 'status': 'SUCCESS'}}))
    with pytest.raises(CustomException):
        asyncio.run(Service.status(UUID(RUN_ID)))


def test_http_routes_rbac_and_uuid(monkeypatch, upstream):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient
    # Initialize the system package in the same order as the app bootstrap.
    from app.api.v1.module_system.auth.schema import AuthSchema  # noqa: F401
    from app.core.dependencies import get_current_user
    from app.plugin.module_xinlan.integration.controller import IntegrationRouter

    monkeypatch.setattr(settings, 'OPERATION_LOG_RECORD', False)
    app = FastAPI()
    app.include_router(IntegrationRouter, prefix='/api/v1/xinlan')
    @app.exception_handler(CustomException)
    async def custom_error(_, exc):
        return JSONResponse(status_code=exc.status_code, content={'success': False, 'msg': exc.msg})

    async def anonymous():
        raise CustomException(msg='未登录', status_code=401)
    app.dependency_overrides[get_current_user] = anonymous
    with TestClient(app) as client:
        url = '/api/v1/xinlan/integration/incremental-sync'
        assert client.post(url).status_code == 401
        assert client.get(url + '/' + RUN_ID).status_code == 401
        auth = SimpleNamespace(user=SimpleNamespace(id=1, is_superuser=False, roles=[]), tenant_id='1')
        app.dependency_overrides[get_current_user] = lambda: auth
        assert client.post(url).status_code == 403
        auth.user.is_superuser = True
        upstream(lambda _: httpx.Response(202, json={'ok': True, 'run': {'run_id': RUN_ID, 'status': 'QUEUED'}}))
        assert client.post(url).json()['data']['status'] == 'QUEUED'
        assert client.get(url + '/invalid-job').status_code == 422
        upstream(lambda _: httpx.Response(200, json={'ok': True, 'run': {'run_id': RUN_ID, 'status': 'SUCCESS'}}))
        assert client.get(url + '/' + RUN_ID).json()['data']['status'] == 'SUCCESS'
