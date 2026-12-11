from pathlib import Path

import pytest

from assistant_bench import resolution
from assistant_bench.catalog import System, SystemAlias, load_systems
from assistant_bench.families import Family, load_family
from assistant_bench.harnesses import agent_kwargs, fingerprint
from assistant_bench.messages import InputError
from assistant_bench.paths import FAMILIES_DIR
from support import (
    VOTES,
    make_system,
    voted_tasks,
    with_settings,
    write_checkers_family,
    write_task_family,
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


class TestRunnableSystems:
    def test_resolves_only_listed_systems_under_each_family_harness(
        self, families_dir: Path
    ) -> None:
        write_votes_family(families_dir, ['large'], name='writing')
        write_task_family(families_dir, 'echo', name='coding', systems=('large',))
        write_task_family(families_dir, name='smoke')
        system = make_system(name='large')

        runnable = resolution.runnable_systems(
            {'large': system, 'author-only': make_system(name='author-only')}
        )

        assert runnable == {
            'coding': [system.model_copy(update={'harness': 'terminus-2'})],
            'smoke': [],
            'writing': [system],
        }

    def test_names_an_undefined_system_and_its_family(self, families_dir: Path) -> None:
        write_votes_family(families_dir, ['missing'], name='writing')

        with pytest.raises(
            InputError, match='Family `writing`.*`missing`.*systems.toml'
        ):
            resolution.runnable_systems({})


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

        (resolved,) = resolution.resolve_family_systems(family, {base.name: base})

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
            resolution.resolve_family_systems(family, {base.name: base})


class TestListedSystems:
    def test_instruction_pairs_keep_their_agent_kwargs_and_storage_keys(self) -> None:
        systems = load_systems()
        family = load_family('instructions-format')
        prompt = (
            (FAMILIES_DIR / 'instructions-format' / 'prompts' / 'claude-code.txt')
            .read_text()
            .strip()
        )

        members = resolution.listed_systems(family, systems)
        resolution.check_systems(family, members)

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

        listed = resolution.listed_systems(family, systems)
        resolution.check_systems(family, listed)
        members = {s.name: s for s in resolution.family_systems(family, listed)}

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
            resolution.listed_systems(family, {base.name: base})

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
            resolution.listed_systems(family, {})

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
            resolution.listed_systems(family, {base.name: base})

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
            resolution.listed_systems(family, {base.name: base})


class TestCheckSystems:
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

        resolution.check_systems(family, [system])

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
        resolution.check_systems(family, [bare, instructed])

        changed = instructed.model_copy(
            update={'context_window': instructed.context_window + 1}
        )
        with pytest.raises(InputError, match='differ only'):
            resolution.check_systems(family, [bare, changed])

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
                make_system(harness='unknown', version='1.2.3'),
                'System `acme-large`: harness `unknown` is not one of `generate`, '
                '`terminus-2`, `claude-code`, `codex`.',
                id='unknown-system-harness',
            ),
            pytest.param(
                'terminus-2',
                make_system(harness='terminus-2', version='1.2.3'),
                'System `acme-large`: harness `terminus-2` is not an installed '
                'harness. Choose among `claude-code`, `codex`.',
                id='non-installed-harness-with-version',
            ),
            pytest.param(
                'terminus-2',
                make_system(harness='generate', version='1.2.3'),
                'System `acme-large`: harness `generate` is not an installed '
                'harness. Choose among `claude-code`, `codex`.',
                id='generate-harness-with-version-on-terminus-family',
            ),
            pytest.param(
                'codex',
                make_system(
                    harness='generate', version='1.2.3', api='openai-responses'
                ),
                'System `acme-large`: harness `generate` is not an installed '
                'harness. Choose among `claude-code`, `codex`.',
                id='generate-harness-with-version-on-codex-family',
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
            resolution.check_systems(family, [system])

        assert str(error.value) == message

    def test_requires_a_task_environment_for_an_installed_agent(self) -> None:
        system = make_system(harness='codex', version='1.2.3', api='openai-responses')

        with pytest.raises(InputError, match='requires a task environment'):
            resolution.check_systems(VOTES, [system])


class TestFamilySystems:
    def test_runs_every_system_of_a_task_family_under_its_harness(
        self, families_dir: Path
    ) -> None:
        family = voted_tasks(families_dir)
        system = make_system()

        (run,) = resolution.family_systems(family, [system])

        assert run == system.model_copy(update={'harness': 'terminus-2'})
        assert fingerprint(run) != fingerprint(system)

    def test_keeps_the_systems_of_a_case_family(self) -> None:
        systems = [make_system(prompt='Be brief.')]

        run = resolution.family_systems(VOTES, systems)

        assert run == systems
