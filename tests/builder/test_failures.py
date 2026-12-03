import asyncio

import pytest

from nanobot.builder.generator import AppGenerator
from nanobot.builder.server import BuilderServer
from nanobot.builder.store import BuilderError
from nanobot.config.schema import BuilderConfig
from nanobot.providers.base import LLMResponse

ARTIFACT = {'title': '原应用', 'html': '<html><head></head><body>已保存</body></html>', 'summary': '已有版本'}


class MissingArtifactProvider:
    async def chat_with_retry(self, **kwargs):
        return LLMResponse(content='我已经做好了，但没有调用提交工具。')


class HangingProvider:
    async def chat_with_retry(self, **kwargs):
        await asyncio.sleep(30)


@pytest.mark.parametrize('provider,expected', [(MissingArtifactProvider(), BuilderError), (HangingProvider(), TimeoutError)])
async def test_missing_submission_and_provider_timeout_never_produce_artifact(tmp_path, provider, expected):
    config = BuilderConfig(data_dir=tmp_path, _env_file=None).model_copy(update={'timeout_seconds': 0.01})
    generator = AppGenerator(config, provider=provider)

    async def emit(*args):
        pass

    with pytest.raises(expected):
        await generator.generate({'active': None, 'messages': [{'role': 'user', 'content': '做一个清单'}]}, emit)


@pytest.mark.parametrize('failure,message', [(TimeoutError(), '超时'), (RuntimeError('private provider details'), '模型服务暂时不可用')])
async def test_generation_failures_report_reason_and_preserve_previous_revision(tmp_path, failure, message):
    class FailingGenerator:
        async def generate(self, snapshot, emit):
            raise failure

    app = BuilderServer(BuilderConfig(data_dir=tmp_path, _env_file=None), generator=FailingGenerator())
    project = app.store.create_project('visitor', '学习工具')['project']['id']
    previous = app.store.begin_run('visitor', project, 'previous', '创建', 20, 100)
    app.store.finish_run(previous['id'], ARTIFACT, {})
    active = app.store.snapshot('visitor', project)['active']['id']
    pending = app.store.begin_run('visitor', project, 'retry', '修改', 20, 100)
    events = []

    async def broadcast(owner, event):
        events.append(event)

    app.broadcast = broadcast
    await app.generate('visitor', project, pending['id'])
    snapshot = app.store.snapshot('visitor', project)
    assert snapshot['active']['id'] == active
    assert len(snapshot['revisions']) == 1
    assert snapshot['run']['status'] == 'failed'
    assert message in snapshot['run']['error']
    assert events[-1]['type'] == 'builder.generation.failed'
    assert events[-1]['project_id'] == project
    assert events[-1]['run_id'] == pending['id']
    assert 'private provider details' not in str(events)
    await app.close()
