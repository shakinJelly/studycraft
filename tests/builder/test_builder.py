import asyncio
import json

import aiohttp
import pytest
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from nanobot.builder.generator import AppGenerator, validate_artifact
from nanobot.builder.server import BuilderServer
from nanobot.builder.store import BuilderError, BuilderStore
from nanobot.config.schema import BuilderConfig
from nanobot.providers.base import LLMResponse, ToolCallRequest

HTML = '<!doctype html><html><head><title>Tasks</title></head><body><button>完成</button><script>console.log("ready")</script></body></html>'
ARTIFACT = {'title': '学习任务', 'html': HTML, 'summary': '可添加和完成学习任务。'}


@pytest.fixture
def store(tmp_path):
    instance = BuilderStore(tmp_path / 'builder.sqlite3')
    yield instance
    instance.close()


def create(store, owner='alice'):
    return store.create_project(owner, '任务清单')['project']['id']


def run(store, project, key='first', owner='alice'):
    return store.begin_run(owner, project, key, '创建任务清单', 20, 100)


def test_revisions_restore_keeps_student_data_and_future_versions(store):
    project = create(store)
    first = run(store, project)
    store.finish_run(first['id'], ARTIFACT, {})
    revision1 = store.snapshot('alice', project)['active']['id']
    store.save_state('alice', project, {'tasks': [{'title': '线性代数', 'done': False}]}, 0)
    second = run(store, project, 'second')
    store.finish_run(second['id'], {**ARTIFACT, 'title': '蓝色学习任务'}, {})
    revision2 = store.snapshot('alice', project)['active']['id']
    snapshot = store.restore('alice', project, revision1)
    assert snapshot['active']['id'] == revision1
    assert len(snapshot['revisions']) == 2
    assert store.load_state('alice', project)['data']['tasks'][0]['title'] == '线性代数'
    assert store.restore('alice', project, revision2)['active']['id'] == revision2


@pytest.mark.parametrize('operation', ['snapshot', 'load_state', 'save_state', 'restore', 'begin_run'])
def test_owner_scope_applies_to_every_operation(store, operation):
    project = create(store)
    arguments = {
        'snapshot': (), 'load_state': (), 'save_state': ({}, 0),
        'restore': ('fake-version',), 'begin_run': ('request', 'prompt', 20, 100),
    }
    with pytest.raises(BuilderError, match='权限'):
        getattr(store, operation)('bob', project, *arguments[operation])
    assert store.list_projects('bob') == []


def test_run_idempotency_concurrency_and_quota(store):
    project = create(store)
    first = run(store, project)
    assert run(store, project)['id'] == first['id']
    with pytest.raises(BuilderError, match='正在生成'):
        run(store, project, 'duplicate')
    with pytest.raises(BuilderError, match='生成期间'):
        store.restore('alice', project, 'version')
    store.fail_run(first['id'], '模拟失败')
    with pytest.raises(BuilderError, match='额度'):
        store.begin_run('alice', project, 'third', 'prompt', 1, 100)
    assert store.snapshot('alice', project)['active'] is None


def test_failed_generation_does_not_replace_working_version(store):
    project = create(store)
    first = run(store, project)
    store.finish_run(first['id'], ARTIFACT, {})
    revision = store.snapshot('alice', project)['active']['id']
    second = run(store, project, 'second')
    store.fail_run(second['id'], '模型超时')
    assert store.snapshot('alice', project)['active']['id'] == revision


def test_restart_preserves_data_and_interrupts_pending_run(tmp_path):
    path = tmp_path / 'app.sqlite3'
    store = BuilderStore(path)
    project = create(store)
    first = run(store, project)
    store.finish_run(first['id'], ARTIFACT, {})
    store.save_state('alice', project, {'cards': ['persist me']}, 0)
    run(store, project, 'unfinished')
    store.close()
    reopened = BuilderStore(path)
    snapshot = reopened.snapshot('alice', project)
    assert snapshot['run']['status'] == 'interrupted'
    assert snapshot['active']['html'] == HTML
    assert reopened.load_state('alice', project)['data'] == {'cards': ['persist me']}
    reopened.close()


def test_state_conflicts_and_limits_do_not_overwrite_data(store):
    project = create(store)
    store.save_state('alice', project, {'tasks': ['first']}, 0)
    with pytest.raises(BuilderError, match='另一个页面'):
        store.save_state('alice', project, {'tasks': ['stale']}, 0)
    with pytest.raises(BuilderError, match='64 KB'):
        store.save_state('alice', project, {'text': 'a' * 65536}, 1)
    with pytest.raises(BuilderError, match='JSON'):
        store.save_state('alice', project, {'value': float('nan')}, 1)
    assert store.load_state('alice', project)['data'] == {'tasks': ['first']}


@pytest.mark.parametrize('html', [HTML[:-7], HTML.replace('</head>', '<script src="https://example.org/a.js"></script></head>'), HTML.replace('</body>', '<iframe src="/api/settings"></iframe></body>'), HTML.replace('console.log("ready")', 'localStorage.setItem("x","y")')])
def test_invalid_artifacts_are_rejected(html):
    with pytest.raises(BuilderError):
        validate_artifact('Title', html, 'Summary')


class FakeProvider:
    def __init__(self):
        self.calls = 0
        self.tools = None

    async def chat_with_retry(self, **kwargs):
        self.calls += 1
        self.tools = kwargs.get('tools')
        if self.calls == 1:
            return LLMResponse(content=None, tool_calls=[ToolCallRequest('submit', 'submit_app', ARTIFACT)], finish_reason='tool_calls')
        return LLMResponse(content='已完成。')


async def test_real_agent_runner_uses_only_submission_tool(tmp_path):
    provider = FakeProvider()
    generator = AppGenerator(BuilderConfig(data_dir=tmp_path, _env_file=None), provider=provider)
    events = []

    async def emit(kind, payload):
        events.append(kind)

    artifact, usage = await generator.generate({'active': None, 'messages': [{'role':'user', 'content':'创建任务清单'}]}, emit)
    assert artifact['html'] == HTML
    assert provider.calls == 2
    assert [tool['function']['name'] for tool in provider.tools] == ['submit_app']
    assert 'status' in events
    assert isinstance(usage, dict)


class ImmediateGenerator:
    async def generate(self, snapshot, emit):
        await emit('status', {'text': '正在生成应用'})
        return ARTIFACT, {}


async def test_http_and_websocket_full_flow(tmp_path):
    config = BuilderConfig(data_dir=tmp_path, deepseek_api_key='test-key', _env_file=None)
    app = BuilderServer(config, generator=ImmediateGenerator(), static_dir=tmp_path)
    (tmp_path / 'studycraft.html').write_text('<!doctype html><h1>StudyCraft</h1>')
    async with serve(app.handler, '127.0.0.1', 0, process_request=app.process_request) as server:
        port = server.sockets[0].getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as session:
            async with session.get(base + '/') as result:
                assert result.status == 200
                assert 'frame-ancestors' in result.headers['Content-Security-Policy']
            async with session.get(base + '/api/settings') as result:
                assert result.status == 404
            async with session.get(base + '/webui/bootstrap', headers={'Origin':'https://attacker.invalid'}) as result:
                assert result.status == 403
            async with session.get(base + '/webui/bootstrap') as result:
                data = await result.json()
                assert 'HttpOnly' in result.headers['Set-Cookie']
                assert data['model_configured']
            async with connect(f'ws://127.0.0.1:{port}/ws?token={data["token"]}', origin=base) as websocket:
                assert json.loads(await websocket.recv())['type'] == 'builder.ready'
                await websocket.send(json.dumps({'type':'builder.projects.create','title':'任务清单','request_id':'create'}))
                created = json.loads(await websocket.recv())['data']
                project = created['project']['id']
                await websocket.send(json.dumps({'type':'builder.generate','project_id':project,'prompt':'创建任务清单','request_id':'generate'}))
                events = []
                while 'builder.generation.completed' not in events:
                    events.append(json.loads(await asyncio.wait_for(websocket.recv(), 5))['type'])
                assert 'builder.result' in events
                assert app.store.snapshot(data['owner_id'], project)['active']['html'] == HTML
            async with session.get(base + '/webui/bootstrap') as result:
                assert (await result.json())['owner_id'] == data['owner_id']
        async with aiohttp.ClientSession() as stranger:
            async with stranger.get(base + '/webui/bootstrap') as result:
                other = await result.json()
            assert other['owner_id'] != data['owner_id']
            assert app.store.list_projects(other['owner_id']) == []
    await app.close()
