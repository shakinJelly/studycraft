import pytest

from nanobot.builder.server import BuilderServer
from nanobot.builder.store import BuilderError
from nanobot.config.schema import BuilderConfig


async def test_budget_reserves_failed_attempts_and_blocks_new_spend(tmp_path):
    app = BuilderServer(BuilderConfig(data_dir=tmp_path, deepseek_api_key='test-key', monthly_model_budget_usd=0.25, _env_file=None))
    project = app.store.create_project('visitor', '清单')['project']['id']
    run = app.store.begin_run('visitor', project, 'first', '清单', 20, 100)
    app.store.fail_run(run['id'], '断线')
    assert app.store.monthly_model_cost() == 0.25
    with pytest.raises(BuilderError, match='预算'):
        await app.dispatch('visitor', {'type':'builder.generate', 'project_id':project, 'request_id':'second', 'prompt':'清单'})
    assert app.store.load_state('visitor', project)['data'] == {}
    await app.close()
