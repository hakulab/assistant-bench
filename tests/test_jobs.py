import os
import shutil
import subprocess
import sys
from collections import Counter
from contextlib import nullcontext
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from unittest.mock import AsyncMock, Mock, call

import pytest
from harbor.job_diff import DiffAction
from harbor.models.environment_type import EnvironmentType
from harbor.models.job import config as job_config
from harbor.models.job.config import JobConfig, SourceJobConfig
from harbor.models.task.task import Task
from harbor.models.trial import config as trial_config
from harbor.models.trial.result import TrialResult
from openai.types.responses import Response

from assistant_bench import jobs
from assistant_bench.artifacts import MaterializedTrial, build_manifest
from assistant_bench.catalog import System, SystemAlias, load_systems
from assistant_bench.families import (
    Family,
    case_task,
    load_cases,
    load_family,
)
from assistant_bench.harnesses import (
    HOST_ENVIRONMENT,
    agent_kwargs,
    fingerprint,
    generation_spec,
    identity as harness_identity,
    pool_digest,
)
from assistant_bench.harnesses.docker import HOST_OVERLAY
from assistant_bench.harnesses.native import NativeCompletionError
from assistant_bench.harnesses.responses import ResponseResult
from assistant_bench.messages import InputError
from assistant_bench.paths import FAMILIES_DIR
from assistant_bench.state import Run, State
from assistant_bench.tasks import render_tasks
from support import (
    FIXTURES,
    START,
    VOTES,
    PrivateRepository,
    break_setting,
    finish_job,
    make_system,
    planned_actions,
    response,
    reviewed_artifacts,
    voted_tasks,
    with_settings,
    write_checkers_family,
    write_task_family,
    write_trial,
    write_votes_family,
)


def prompted_family(
    tmp_path: Path, family: Family = VOTES, **settings: object
) -> Family:
    prompt_file = tmp_path / family.name / 'prompts' / 'claude-code.txt'
    prompt_file.parent.mkdir(parents=True, exist_ok=True)
    prompt_file.write_text('# Instructions\n\nBe direct.\n')
    return with_settings(family, **settings).model_copy(
        update={'source_root': tmp_path}
    )


class TestListedSystems:
    def test_instruction_pairs_keep_their_agent_kwargs_and_storage_keys(self) -> None:
        systems = load_systems()
        family = load_family('instructions-format')
        prompt = (
            (FAMILIES_DIR / 'instructions-format' / 'prompts' / 'claude-code.txt')
            .read_text()
            .strip()
        )

        members = jobs.listed_systems(family, systems)
        jobs.check_systems(family, members)

        assert {member.name for member in members} == set(systems) | {
            f'{name}-nixos' for name in systems
        }
        for member in members:
            prompted = member.name.endswith('-nixos')
            name = member.name.removesuffix('-nixos')
            base = systems[name]
            expected = base.model_copy(
                update={
                    'name': member.name,
                    'prompt': prompt if prompted else None,
                }
            )
            assert agent_kwargs(member) == agent_kwargs(expected)
            assert member.public_id(family.name) == f'instructions-format/{name}'
            assert member.condition == ('prompted' if prompted else 'default')
            assert member.display_name == (
                f'{base.display_name} · Instructions' if prompted else base.display_name
            )

    @pytest.mark.parametrize(
        ('key', 'model', 'api', 'harness', 'version', 'label'),
        [
            (
                'opus-5.5-claude-code-high',
                'opus-5.5-high',
                'anthropic-messages',
                'claude-code',
                '2.1.319',
                'Claude Opus 5.5 · Claude Code · High',
            ),
            (
                'gpt-6.2-sol-codex-high',
                'gpt-6.2-sol-high',
                'openai-responses',
                'codex',
                '0.167.0',
                'GPT-6.2 Sol · Codex · High',
            ),
        ],
    )
    def test_installed_arms_keep_their_transport_and_pinned_agent(
        self, key: str, model: str, api: str, harness: str, version: str, label: str
    ) -> None:
        systems = load_systems()
        family = load_family('coding-repo')
        old = systems[model].model_copy(
            update={'name': key, 'api': api, 'harness': harness, 'version': version}
        )

        listed = jobs.listed_systems(family, systems)
        jobs.check_systems(family, listed)
        members = {s.name: s for s in jobs.family_systems(family, listed)}

        assert agent_kwargs(members[key]) == agent_kwargs(old)
        assert members[key].public_id(family.name) == f'coding-repo/{model}'
        assert members[key].condition == 'installed'
        assert members[key].display_name == label
        assert members[model].harness == 'terminus-2'
        assert members[model].public_id(family.name) == members[key].public_id(
            family.name
        )
        assert members[model].condition == 'default'

    def test_refuses_alias_shadowing_canonical_key(self, tmp_path: Path) -> None:
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='prompted',
            display_name='Shadow',
            prompt='prompts/claude-code.txt',
        )
        family = prompted_family(
            tmp_path,
            systems=[base.name],
            system_aliases={base.name: alias},
        )

        with pytest.raises(InputError, match='shadow canonical keys'):
            jobs.listed_systems(family, {base.name: base})

    def test_deduplicates_unknown_canonical_keys(self, tmp_path: Path) -> None:
        alias = SystemAlias(
            model_effort='missing-model',
            condition='prompted',
            display_name='Missing Prompted',
            prompt='prompts/claude-code.txt',
        )
        family = prompted_family(
            tmp_path,
            systems=['missing-model', 'missing-prompted'],
            system_aliases={'missing-prompted': alias},
        )

        with pytest.raises(InputError) as error:
            jobs.listed_systems(family, {})

        assert str(error.value).startswith(
            'Family `f` lists `missing-model`, which `systems.toml` does not define.'
        )

    def test_refuses_duplicate_display_name(self, tmp_path: Path) -> None:
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='prompted',
            display_name=base.display_name,
            prompt='prompts/claude-code.txt',
        )
        family = prompted_family(
            tmp_path,
            systems=[base.name, 'prompted'],
            system_aliases={'prompted': alias},
        )

        with pytest.raises(
            InputError, match=f'repeats the display name `{base.display_name}`'
        ):
            jobs.listed_systems(family, {base.name: base})

    def test_refuses_two_aliases_with_the_same_public_id_and_condition(
        self, tmp_path: Path
    ) -> None:
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='prompted',
            display_name='First',
            prompt='prompts/claude-code.txt',
        )
        family = prompted_family(
            tmp_path,
            load_family('instructions-format'),
            pairs=[],
            systems=['first', 'second'],
            system_aliases={
                'first': alias,
                'second': alias.model_copy(update={'display_name': 'Second'}),
            },
        )

        with pytest.raises(InputError, match='repeats the `prompted` condition'):
            jobs.listed_systems(family, {base.name: base})


class TestCheckSystems:
    @pytest.mark.parametrize(
        ('harness', 'system', 'message'),
        [
            pytest.param(
                'unknown',
                make_system(),
                'Family `f`: harness `unknown` is not one of `generate`, '
                '`terminus-2`, `claude-code`, `codex`.',
                id='unknown-harness',
            ),
            pytest.param(
                'generate',
                make_system(),
                'Family `f`: harness `generate` makes one request and never acts '
                "in a task's environment, so choose among `terminus-2`, "
                '`claude-code`, `codex`.',
                id='single-call-harness',
            ),
            pytest.param(
                'terminus-2',
                make_system(prompt='Be brief.'),
                'Family `f` lists `acme-large`, whose prompt the `terminus-2` '
                'harness cannot send. Remove them from `systems`.',
                id='unsent-prompt',
            ),
            pytest.param(
                'terminus-2',
                make_system(harness='codex', version='1.2.3'),
                'System `acme-large`: harness `codex` accepts '
                '`openai-responses` (got `openai-chat-completions`).',
                id='installed-wrong-api',
            ),
            pytest.param(
                'codex',
                make_system(api='openai-responses'),
                'System `acme-large`: set its `harness` and pinned `version` '
                'in `family.toml`.',
                id='installed-missing-version',
            ),
        ],
    )
    def test_rejects_a_system_the_harness_cannot_run(
        self, families_dir: Path, harness: str, system: System, message: str
    ) -> None:
        family = with_settings(voted_tasks(families_dir), harness=harness)

        with pytest.raises(InputError) as error:
            jobs.check_systems(family, [system])

        assert str(error.value) == message

    def test_requires_a_task_environment_for_an_installed_agent(self) -> None:
        system = make_system(harness='codex', version='1.2.3', api='openai-responses')

        with pytest.raises(InputError, match='requires a task environment'):
            jobs.check_systems(VOTES, [system])

    @pytest.mark.parametrize(
        ('family', 'system'),
        [
            pytest.param(VOTES, make_system(prompt='Be brief.'), id='case-family'),
            pytest.param(None, make_system(), id='task-family'),
        ],
    )
    def test_accepts_a_system_the_harness_can_run(
        self, families_dir: Path, family: Family | None, system: System
    ) -> None:
        family = family or voted_tasks(families_dir)

        jobs.check_systems(family, [system])

    def test_pair_generation_and_scoring_identity(self, families_dir: Path) -> None:
        write_checkers_family(families_dir)
        family = load_family('instructions-format')
        bare = make_system(name='acme')
        instructed = bare.model_copy(
            update={
                'name': 'acme-prompted',
                'display_name': 'Acme Instructions',
                'prompt': 'Follow rules.',
            }
        )
        jobs.check_systems(family, [bare, instructed])

        changed = instructed.model_copy(
            update={'context_window': instructed.context_window + 1}
        )
        with pytest.raises(InputError, match='differ only'):
            jobs.check_systems(family, [bare, changed])


class TestFamilySystems:
    def test_runs_every_system_of_a_task_family_under_its_harness(
        self, families_dir: Path
    ) -> None:
        family = voted_tasks(families_dir)
        system = make_system()

        (run,) = jobs.family_systems(family, [system])

        assert run == system.model_copy(update={'harness': 'terminus-2'})
        assert fingerprint(run) != fingerprint(system)

    def test_keeps_the_systems_of_a_case_family(self) -> None:
        systems = [make_system(prompt='Be brief.')]

        run = jobs.family_systems(VOTES, systems)

        assert run == systems


class TestResolveFamilySystems:
    def test_allows_rekeying_a_canonical_configuration(self) -> None:
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='default',
            display_name='Acme Large v2',
        )
        family = with_settings(
            VOTES,
            systems=['acme-large-v2'],
            system_aliases={'acme-large-v2': alias},
        )

        (resolved,) = jobs.resolve_family_systems(family, {base.name: base})

        assert resolved.name == 'acme-large-v2'
        assert resolved.canonical_name == base.name
        assert resolved.condition == 'default'
        assert fingerprint(resolved) == fingerprint(base)

    def test_refuses_duplicate_canonical_fingerprint_bindings(
        self, tmp_path: Path
    ) -> None:
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='first',
            display_name='First',
            prompt='prompts/claude-code.txt',
        )
        family = prompted_family(
            tmp_path,
            systems=['first', 'second'],
            system_aliases={
                'first': alias,
                'second': alias.model_copy(
                    update={'condition': 'second', 'display_name': 'Second'}
                ),
            },
        )

        with pytest.raises(
            InputError, match='conditions `first` and `second` to the same fingerprint'
        ):
            jobs.resolve_family_systems(family, {base.name: base})


class TestRunnableSystems:
    def test_names_an_undefined_system_and_its_family(self, families_dir: Path) -> None:
        write_votes_family(families_dir, ['missing'], name='writing')

        with pytest.raises(
            InputError, match='Family `writing`.*`missing`.*systems.toml'
        ):
            jobs.runnable_systems({})

    def test_resolves_only_listed_systems_under_each_family_harness(
        self, families_dir: Path
    ) -> None:
        write_votes_family(families_dir, ['large'], name='writing')
        write_task_family(families_dir, 'echo', name='coding', systems=('large',))
        write_task_family(families_dir, name='smoke')
        system = make_system(name='large')

        runnable = jobs.runnable_systems(
            {'large': system, 'author-only': make_system(name='author-only')}
        )

        assert runnable == {
            'coding': [system.model_copy(update={'harness': 'terminus-2'})],
            'smoke': [],
            'writing': [system],
        }


class TestDriftedSystems:
    CURRENT = make_system()

    @pytest.mark.parametrize(
        ('kwargs', 'expected'),
        [
            pytest.param(
                {'system': CURRENT.name, 'fingerprint': 'fp-old'},
                [(CURRENT.name, 'fp-old', fingerprint(CURRENT))],
                id='changed-fingerprint',
            ),
            pytest.param(
                {'system': CURRENT.name, 'fingerprint': fingerprint(CURRENT)},
                [],
                id='kept-fingerprint',
            ),
            pytest.param(
                {'system': 'retired', 'fingerprint': 'fp-old'},
                [],
                id='unselected-system',
            ),
            pytest.param({'system': CURRENT.name}, [], id='no-recorded-fingerprint'),
        ],
    )
    def test_returns_each_selected_system_whose_trial_recorded_another_fingerprint(
        self,
        data_dir: Path,
        kwargs: dict[str, str],
        expected: list[tuple[str, str, str]],
    ) -> None:
        write_trial(
            data_dir / 'jobs' / 'f' / 'job-1',
            'a__1',
            trial_config.AgentConfig(import_path='x:Y', kwargs=kwargs),
            task='f/a',
        )

        drifted = jobs.drifted_systems(
            [self.CURRENT], [jobs.job_source(data_dir / 'jobs' / 'f' / 'job-1')]
        )

        assert drifted == expected

    def test_accepts_only_the_retained_trial_with_matching_ignored_spec_path(
        self, data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        system = make_system(name='gpt-6-astra-high', effort='high')
        ignored_spec = generation_spec(
            make_system(name='gpt-6-astra-high', effort='low')
        )
        changed_spec = generation_spec(
            make_system(name='gpt-6-astra-high', max_output_tokens=128)
        )
        source = data_dir / 'jobs' / 'f' / 'job-1'
        for trial, spec in [
            ('ignored', ignored_spec),
            ('changed', changed_spec),
        ]:
            write_trial(
                source,
                trial,
                trial_config.AgentConfig(
                    import_path='x:Y',
                    kwargs={
                        'system': system.name,
                        'fingerprint': pool_digest(spec),
                        'spec': spec.model_dump(mode='json'),
                    },
                ),
                task=f'f/{trial}',
            )

        monkeypatch.setattr(harness_identity, 'IGNORED_SPEC_PATHS', ('options.effort',))

        assert jobs.drifted_systems([system], [jobs.job_source(source)]) == [
            (system.name, pool_digest(changed_spec), fingerprint(system))
        ]

    def test_returns_each_system_once_per_recorded_fingerprint(
        self, data_dir: Path
    ) -> None:
        large = make_system()
        small = make_system(name='acme-small', route='acme/small')
        for trial, system in (
            ('a__small', small),
            ('a__large', large),
            ('b__large', large),
        ):
            write_trial(
                data_dir / 'jobs' / 'f' / 'job-1',
                trial,
                trial_config.AgentConfig(
                    import_path='x:Y',
                    kwargs={'system': system.name, 'fingerprint': 'fp-old'},
                ),
                task=f'f/{trial}',
            )

        drifted = jobs.drifted_systems(
            [small, large], [jobs.job_source(data_dir / 'jobs' / 'f' / 'job-1')]
        )

        assert drifted == [
            ('acme-large', 'fp-old', fingerprint(large)),
            ('acme-small', 'fp-old', fingerprint(small)),
        ]


class TestJob:
    @pytest.mark.parametrize(
        ('status', 'reason', 'refusal'),
        [
            ('failed', None, None),
            ('incomplete', 'content_filter', None),
            ('completed', None, 'I cannot answer.'),
        ],
        ids=['failed', 'filtered', 'refused'],
    )
    def test_retries_infrastructure_failures_without_regenerating_bad_responses(
        self, data_dir: Path, status: str, reason: str | None, refusal: str | None
    ) -> None:
        result = ResponseResult(
            Response.model_validate(
                response(status=status, incomplete_reason=reason, refusal=refusal)
            ),
            'req-1',
        )
        config = jobs.job(
            VOTES, [make_system(api='openai-responses')], [], root=data_dir, sources=[]
        )

        with pytest.raises(NativeCompletionError) as error:
            result.check(complete=True)

        assert not config.retry.is_retryable(type(error.value).__name__)
        assert config.retry.is_retryable('APIConnectionError')
        assert config.retry.is_retryable('InternalServerError')
        assert config.retry.max_retries == 0
        assert not config.retry.is_retryable('AgentTimeoutError')
        assert not config.retry.is_retryable('VerifierTimeoutError')

    def test_runs_each_case_system_through_generate_in_its_route_group(
        self, data_dir: Path
    ) -> None:
        large = make_system(prompt='Be brief.')
        small = make_system(name='small', route='acme/small', effort=None)
        task = data_dir / 'tasks' / 'f' / 'c'

        job = jobs.job(VOTES, [large, small], [task], root=data_dir, sources=[])

        assert [
            (agent.import_path, agent.model_name, agent.concurrency_group)
            for agent in job.agents
        ] == [
            ('assistant_bench.harnesses.generate:Generate', 'acme/large', 'acme/large'),
            ('assistant_bench.harnesses.generate:Generate', 'acme/small', 'acme/small'),
        ]
        assert job.agents[0].kwargs == {
            'api': 'openai-chat-completions',
            'system': 'acme-large',
            'fingerprint': fingerprint(large),
            'spec': generation_spec(large).model_dump(mode='json'),
            'effort': 'medium',
            'system_prompt': 'Be brief.',
            'max_output_tokens': 64,
        }
        assert job.n_samples == 2
        assert job.n_concurrent_trials == jobs.N_CONCURRENT_TRIALS
        assert job.retry.max_retries == 0
        assert job.verifier.disable
        assert job.environment == trial_config.EnvironmentConfig(
            import_path=HOST_ENVIRONMENT, kwargs={'auto_mounting': True}
        )
        assert job.jobs_dir == data_dir / 'jobs' / 'f'
        assert [t.path for t in job.tasks] == [task]

    def test_runs_a_task_family_under_its_harness_with_the_verifier(
        self, families_dir: Path, data_dir: Path
    ) -> None:
        family = voted_tasks(families_dir, 'echo')
        systems = jobs.family_systems(family, [make_system()])
        task = case_task(family, 'echo')

        job = jobs.job(family, systems, [task], root=data_dir, sources=[])

        (agent,) = job.agents
        assert (agent.import_path, agent.model_name, agent.concurrency_group) == (
            'assistant_bench.harnesses.terminus:Terminus',
            'acme/large',
            'acme/large',
        )
        assert agent.kwargs == {
            'api': 'openai-chat-completions',
            'system': 'acme-large',
            'fingerprint': fingerprint(systems[0]),
            'spec': generation_spec(systems[0]).model_dump(mode='json'),
            'llm_call_kwargs': {'max_completion_tokens': 64},
            'model_info': {'max_input_tokens': 8128, 'max_output_tokens': 64},
            'reasoning_effort': 'medium',
            'record_terminal_session': False,
        }
        assert job.n_concurrent_trials == jobs.N_CONCURRENT_CONTAINERS
        assert not job.verifier.disable
        assert job.environment == trial_config.EnvironmentConfig(
            type=EnvironmentType.DOCKER
        )
        assert job.jobs_dir == data_dir / 'jobs' / 'f'
        assert [t.path for t in job.tasks] == [task]

    def test_keeps_a_successful_authored_task_reusable_at_its_declared_deadline(
        self, families_dir: Path, data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        family = voted_tasks(families_dir, 'echo')
        systems = jobs.family_systems(family, [make_system()])
        task = case_task(family, 'echo')
        monkeypatch.setattr('assistant_bench.tasks.AGENT_TIMEOUT_SEC', 900.0)
        old = jobs.job(family, systems, [task], root=data_dir, sources=[]).model_copy(
            update={'job_name': 'old-deadline'}
        )
        first = finish_job(old)
        monkeypatch.setattr('assistant_bench.tasks.AGENT_TIMEOUT_SEC', 3600.0)

        current = jobs.job(
            family, systems, [task], root=data_dir, sources=[jobs.job_source(first)]
        )

        assert Task(task).config.agent.timeout_sec == 120.0
        assert current.agents == old.agents
        assert [
            (task_name, action) for task_name, _, action in planned_actions(current)
        ] == [('f/echo', DiffAction.REUSE)]

    def test_lists_only_the_trial_proxy_in_a_mixed_harness_job(
        self,
        families_dir: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        credentials = {'GH_TOKEN': 'primary-token', 'GITHUB_TOKEN': 'fallback-token'}
        for name, value in credentials.items():
            monkeypatch.setenv(name, value)
        family = voted_tasks(families_dir)
        system = make_system(harness='codex', version='1.2.3', api='openai-responses')
        ordinary = make_system(name='other')

        selected = jobs.family_systems(family, [system, ordinary])
        config = jobs.job(family, selected, [], root=tmp_path, sources=[])

        assert [agent.import_path for agent in config.agents] == [
            'assistant_bench.harnesses.installed:Codex',
            'assistant_bench.harnesses.terminus:Terminus',
        ]
        assert config.agents[0].model_name == 'openai/acme/large'
        assert (
            config.environment.import_path
            == 'assistant_bench.harnesses.docker:InstalledDocker'
        )
        assert config.environment.extra_docker_compose == [HOST_OVERLAY]
        assert config.agents[0].extra_allowed_hosts == ['host.docker.internal']
        assert config.agents[1].extra_allowed_hosts == []
        assert system.harness == 'codex'
        assert all(
            value not in config.model_dump_json() for value in credentials.values()
        )

    def test_uses_docker_environment_when_a_job_has_no_systems(
        self, tmp_path: Path
    ) -> None:
        config = jobs.job(VOTES, [], [], root=tmp_path, sources=[])

        assert config.environment == trial_config.EnvironmentConfig(
            type=EnvironmentType.DOCKER
        )

    def test_harbor_reuses_and_regrades_the_original_installed_agent_trials(
        self, families_dir: Path, data_dir: Path
    ) -> None:
        systems = load_systems()
        family = load_family('coding-repo', root=FAMILIES_DIR)
        fixture = voted_tasks(families_dir, 'keep', 'regrade')
        tasks = [case_task(fixture, task) for task in ('keep', 'regrade')]
        name = 'gpt-6.2-sol-codex-high'
        previous = systems['gpt-6.2-sol-high'].model_copy(
            update={
                'name': name,
                'api': 'openai-responses',
                'harness': 'codex',
                'version': '0.167.0',
            }
        )
        archived = finish_job(
            jobs.job(family, [previous], tasks, root=data_dir, sources=[])
        )
        files = {
            path: path.read_bytes() for path in archived.rglob('*') if path.is_file()
        }
        break_setting(tasks[1], ('task', 'version'), '1.1.0')
        selected = [
            system
            for system in jobs.listed_systems(family, systems)
            if system.public_id(family.name) == 'coding-repo/gpt-6.2-sol-high'
            and system.condition == 'installed'
        ]
        sources = [jobs.job_source(archived)]
        current = jobs.job(family, selected, tasks, root=data_dir, sources=sources)

        assert {
            task_name: action for task_name, _, action in planned_actions(current)
        } == {
            'f/keep': DiffAction.REUSE,
            'f/regrade': DiffAction.REGRADE,
        }
        assert {
            path: path.read_bytes() for path in archived.rglob('*') if path.is_file()
        } == files

    def test_diffs_against_the_earlier_jobs_of_the_family(self, data_dir: Path) -> None:
        jobs_dir = data_dir / 'jobs' / 'f'
        for name in ('job-1', 'job-2', 'job-3'):
            (jobs_dir / name).mkdir(parents=True)
        for name in ('job-1', 'job-3'):
            (jobs_dir / name / 'result.json').write_text('{}')

        sources = [jobs.job_source(jobs_dir / name) for name in ('job-1', 'job-3')]
        job = jobs.job(VOTES, [make_system()], [], root=data_dir, sources=sources)

        assert job.source_jobs == [
            SourceJobConfig(action='diff', type='local', path=jobs_dir / name)
            for name in ('job-1', 'job-3')
        ]

    def test_names_jobs_in_start_order_within_one_second(
        self, data_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        starts = iter(START + timedelta(milliseconds=ms) for ms in range(3))

        class Clock(datetime):
            @classmethod
            def now(cls, tz: tzinfo | None = None) -> Clock:
                return cls.fromtimestamp(next(starts).timestamp())

        monkeypatch.setattr(jobs, 'datetime', Clock)
        monkeypatch.setattr(job_config, 'datetime', Clock)

        names = [
            JobConfig().job_name,
            *(
                jobs.job(VOTES, [make_system()], [], root=data_dir, sources=[]).job_name
                for _ in range(2)
            ),
        ]

        assert names[0] < names[1] < names[2]


class TestCheckJob:
    def test_checks_each_task_once_independently_of_benchmark_samples(
        self, data_dir: Path
    ) -> None:
        earlier = data_dir / 'checks' / 'smoke' / 'job-1'
        earlier.mkdir(parents=True)
        (earlier / 'result.json').touch()
        family = with_settings(load_family('smoke'), samples=5)
        task = case_task(family, 'echo')

        job = jobs.check_job(family, [task], root=data_dir)

        assert [(agent.name, agent.import_path) for agent in job.agents] == [
            ('oracle', None),
            ('nop', None),
        ]
        assert job.n_samples == 1
        assert job.n_concurrent_trials == jobs.N_CONCURRENT_CONTAINERS
        assert [t.path for t in job.tasks] == [task]
        assert not job.verifier.disable
        assert job.environment == trial_config.EnvironmentConfig(
            type=EnvironmentType.DOCKER
        )
        assert job.source_jobs == []
        assert job.jobs_dir == data_dir / 'checks' / 'smoke'


class TestMaterializeSources:
    def test_batches_distinct_runs_and_preserves_harbor_reuse_and_regrade(
        self,
        families_dir: Path,
        tmp_path: Path,
        private_repository: PrivateRepository,
        private_state: State,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        family = voted_tasks(families_dir, 'again', 'echo')
        systems = jobs.family_systems(family, [make_system()])
        tasks = [case_task(family, name) for name in ('again', 'echo')]
        original = tmp_path / 'original'
        archives: list[MaterializedTrial] = []
        for name, samples in [('run-a', 2), ('run-b', 1)]:
            config = jobs.job(
                with_settings(family, samples=samples),
                systems,
                tasks,
                root=original,
                sources=[],
            ).model_copy(update={'job_name': name})
            directory = finish_job(config)
            private_state.create_run(
                Run(
                    id=name,
                    scope=family.name,
                    job=name,
                    code_revision='1' * 40,
                    case_revision=private_repository.revision,
                    created_at=START.isoformat(),
                )
            )
            for result_path in sorted(directory.glob('*/result.json')):
                result = TrialResult.model_validate_json(result_path.read_bytes())
                (result_path.parent / 'config.json').write_text(
                    result.config.model_dump_json()
                )
                archives.append(
                    MaterializedTrial(
                        directory,
                        build_manifest(
                            directory,
                            scope=family.name,
                            run_id=name,
                            artifact_id=str(result.id),
                            trial_id=str(result.id),
                            job_name=name,
                            trial_name=result.trial_name,
                            code_revision='1' * 40,
                            case_revision=private_repository.revision,
                        ),
                    )
                )
        references = reviewed_artifacts(private_repository.client, archives)
        for archive, reference in zip(archives, references, strict=True):
            manifest = archive.manifest
            private_state.record_pending_artifact(
                manifest.run_id,
                manifest.trial_name,
                manifest.trial_id,
                reference.commit_sha,
                reference.path,
                reference.manifest_digest,
            )
        for run_id in {archive.manifest.run_id for archive in archives}:
            private_state.seal_publication(run_id)
            reference = next(
                reference
                for archive, reference in zip(archives, references, strict=True)
                if archive.manifest.run_id == run_id
            )
            private_state.finalize_publication(run_id, reference.commit_sha)
        generation = private_state.artifact_generation(family.name)
        shutil.rmtree(original)
        lookup = Mock(wraps=private_state.run)
        batch = Mock(wraps=private_repository.client.materialize_trials)
        monkeypatch.setattr(private_state, 'run', lookup)
        monkeypatch.setattr(private_repository.client, 'materialize_trials', batch)

        sources = jobs.materialize_sources(
            family,
            private_state,
            private_repository.client,
            tmp_path / 'fresh',
            private_root=tmp_path / 'private',
            generation=generation,
        )

        assert lookup.call_args_list == [call('run-a'), call('run-b')]
        batch.assert_called_once()
        assert all(not path.is_relative_to(original) for _, path in sources)
        for minor_bump, expected in [
            (False, DiffAction.REUSE),
            (True, DiffAction.REGRADE),
        ]:
            if minor_bump:
                break_setting(tasks[1], ('task', 'version'), '1.1.0')
            current = jobs.job(
                with_settings(family, samples=2),
                systems,
                tasks,
                root=tmp_path / 'fresh',
                sources=sources,
            )

            assert Counter(
                (task_name, action)
                for task_name, _, action in planned_actions(current, sources)
            ) == {
                ('f/again', DiffAction.REUSE): 2,
                ('f/echo', expected): 2,
            }


class TestPendingTrials:
    def test_counts_the_trials_harbor_would_rerun(self, data_dir: Path) -> None:
        family = load_family('smoke-text')
        large = make_system()
        small = make_system(name='small', route='acme/small')
        tasks = render_tasks(family, load_cases(family)[:2], root=data_dir)
        first = finish_job(
            jobs.job(family, [large], tasks[:1], root=data_dir, sources=[]).model_copy(
                update={'job_name': 'old'}
            )
        )

        pending = jobs.pending_trials(
            jobs.job(
                family,
                [large, small],
                tasks,
                root=data_dir,
                sources=[jobs.job_source(first)],
            )
        )

        assert pending == Counter({'acme-large': 1, 'small': 2})

    def test_counts_no_regrade_of_a_minor_bumped_task(
        self, families_dir: Path, data_dir: Path
    ) -> None:
        family = voted_tasks(families_dir, 'again', 'echo')
        systems = jobs.family_systems(family, [make_system()])
        tasks = [case_task(family, task_id) for task_id in ('again', 'echo')]
        first = finish_job(jobs.job(family, systems, tasks, root=data_dir, sources=[]))
        break_setting(tasks[1], ('task', 'version'), '1.1.0')
        job = jobs.job(
            family, systems, tasks, root=data_dir, sources=[jobs.job_source(first)]
        )
        assert [action for _, _, action in planned_actions(job)] == [
            DiffAction.REUSE,
            DiffAction.REGRADE,
        ]

        pending = jobs.pending_trials(job)

        assert pending == Counter()

    def test_counts_nothing_without_tasks(self, data_dir: Path) -> None:
        pending = jobs.pending_trials(
            jobs.job(VOTES, [make_system()], [], root=data_dir, sources=[])
        )

        assert pending == Counter()


class TestRunJob:
    @staticmethod
    def stub_harbor(
        directory: Path, monkeypatch: pytest.MonkeyPatch, exit_code: int
    ) -> Path:
        """Install a recording Harbor CLI beside the fake interpreter."""
        harbor = directory / 'harbor'
        shutil.copyfile(FIXTURES / 'recording-harbor.sh', harbor)
        harbor.chmod(0o755)
        monkeypatch.setenv('STUB_HARBOR_EXIT_CODE', str(exit_code))
        environment = jobs.harbor_environment()

        def stub_environment(extra_vars: object = ()) -> dict[str, str]:
            return environment | {'STUB_HARBOR_EXIT_CODE': str(exit_code)}

        monkeypatch.setattr(jobs, 'harbor_environment', stub_environment)
        monkeypatch.setattr(sys, 'executable', str(directory / 'python'))
        return harbor

    def test_checks_installed_context_before_downloads_or_harbor(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config = JobConfig(
            agents=[
                trial_config.AgentConfig(
                    import_path='assistant_bench.harnesses.installed:Codex',
                    kwargs={'version': '1.2.3'},
                )
            ]
        )
        engine = Mock()
        download = Mock()
        run = Mock()
        monkeypatch.setattr(
            jobs,
            'check_local_context',
            AsyncMock(side_effect=InputError('context refused')),
        )
        monkeypatch.setattr(subprocess, 'check_output', engine)
        monkeypatch.setattr(jobs, 'artifact', download)
        monkeypatch.setattr(subprocess, 'run', run)

        with pytest.raises(InputError, match='context refused'):
            jobs.run_job(config)

        engine.assert_not_called()
        download.assert_not_called()
        run.assert_not_called()

    def test_runs_harbor_on_the_config(
        self, data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        harbor = self.stub_harbor(tmp_path, monkeypatch, 0)
        family = load_family('smoke')
        job = jobs.check_job(family, [case_task(family, 'echo')], root=data_dir)

        job_dir = jobs.run_job(job)

        args = Path(f'{harbor}.args').read_text().splitlines()
        assert args[:2] == ['run', '--config']
        assert args[3:] == ['--yes']
        assert JobConfig.model_validate_json(Path(f'{harbor}.json').read_text()) == job
        assert job_dir == data_dir / 'checks' / 'smoke' / job.job_name

    def test_raises_when_harbor_fails(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.stub_harbor(tmp_path, monkeypatch, 3)
        family = load_family('smoke')
        job = jobs.check_job(family, [case_task(family, 'echo')], root=tmp_path)

        with pytest.raises(subprocess.CalledProcessError) as error:
            jobs.run_job(job)

        assert error.value.returncode == 3

    @pytest.mark.parametrize('captured', [False, True], ids=['terminal', 'private-log'])
    @pytest.mark.parametrize('exit_code', [0, 3], ids=['success', 'failure'])
    def test_captures_both_streams_only_when_a_private_log_is_requested(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capfd: pytest.CaptureFixture[str],
        captured: bool,
        exit_code: int,
    ) -> None:
        harbor = self.stub_harbor(tmp_path, monkeypatch, exit_code)
        harbor.write_text(
            harbor.read_text().replace(
                'exit "$STUB_HARBOR_EXIT_CODE"',
                "printf 'backend-private-47\\n'\n"
                "printf 'private-error-53\\n' >&2\n"
                'exit "$STUB_HARBOR_EXIT_CODE"',
            )
        )
        family = load_family('smoke')
        job = jobs.check_job(family, [case_task(family, 'echo')], root=tmp_path)
        log = job.jobs_dir / f'{job.job_name}.log' if captured else None
        run = Mock(wraps=subprocess.run)
        monkeypatch.setattr(subprocess, 'run', run)

        with (
            pytest.raises(subprocess.CalledProcessError) if exit_code else nullcontext()
        ):
            jobs.run_job(job, log=log)

        terminal = capfd.readouterr()
        if log is None:
            assert terminal.out == 'backend-private-47\n'
            assert terminal.err == 'private-error-53\n'
            assert 'stdout' not in run.call_args.kwargs
        else:
            assert terminal.out == terminal.err == ''
            assert log.read_text() == 'backend-private-47\nprivate-error-53\n'
            assert log.stat().st_mode & 0o777 == 0o600
            assert run.call_args.kwargs['stdout'].closed
        assert not jobs.job_path(job).exists()

    def test_creates_private_logs_atomically_with_owner_only_mode(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.stub_harbor(tmp_path, monkeypatch, 0)
        family = load_family('smoke')
        job = jobs.check_job(family, [case_task(family, 'echo')], root=tmp_path)
        log = job.jobs_dir / f'{job.job_name}.log'
        real_open = os.open
        opened: list[tuple[Path, int, int]] = []

        def record_open(
            path: str | bytes | os.PathLike[str], flags: int, mode: int = 0o777
        ) -> int:
            opened.append((Path(os.fsdecode(path)), flags, mode))
            return real_open(path, flags, mode)

        monkeypatch.setattr(os, 'open', record_open)

        jobs.run_job(job, log=log)

        assert [entry for entry in opened if entry[0] == log] == [
            (log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        ]
        assert log.stat().st_mode & 0o777 == 0o600


class TestHarborEnvironment:
    def test_keeps_host_tools_and_endpoint_files_while_dropping_assistant_settings(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        execution_only = (
            'GH_TOKEN',
            'GITHUB_TOKEN',
            'BENCH_DATA_REPOSITORY',
            'BENCH_D1_TOKEN_FILE',
            'BENCH_D1_ENV_FILE',
        )
        values = {
            'PATH': '/usr/bin',
            'BENCH_API_KEY_FILE': '/tmp/example-key',
            'DOCKER_HOST': 'unix:///tmp/example.sock',
            'XDG_DATA_HOME': '/tmp/example-data',
            'GH_TOKEN': 'primary-token',
            'GITHUB_TOKEN': 'fallback-token',
            'BENCH_DATA_REPOSITORY': 'example/private-data',
            'BENCH_D1_TOKEN_FILE': '/tmp/example-d1-token',
            'BENCH_D1_ENV_FILE': '/tmp/example-d1-env',
            'OPENAI_API_KEY': 'host-secret',
            'ANTHROPIC_CUSTOM_HEADERS': 'x-host: host-secret',
            'CLAUDE_CODE_MAX_TURNS': '1',
        }
        for name, value in values.items():
            monkeypatch.setenv(name, value)

        default = jobs.harbor_environment()
        opted_in = jobs.harbor_environment(execution_only)

        for name in (
            'PATH',
            'BENCH_API_KEY_FILE',
            'DOCKER_HOST',
            'XDG_DATA_HOME',
        ):
            assert default[name] == values[name]
            assert opted_in[name] == values[name]
        for name in execution_only:
            assert name not in default
            assert opted_in[name] == values[name]
        for name in (
            'OPENAI_API_KEY',
            'ANTHROPIC_CUSTOM_HEADERS',
            'CLAUDE_CODE_MAX_TURNS',
        ):
            assert name not in default
            assert name not in opted_in
