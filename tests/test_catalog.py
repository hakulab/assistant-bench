import textwrap
from pathlib import Path
from typing import Any

import pytest

from assistant_bench.catalog import (
    CatalogModel,
    Price,
    SystemAlias,
    SystemConfig,
    load_models,
    load_systems,
    parse_models,
    parse_systems,
    resolve_alias,
    resolve_system,
)
from assistant_bench.harnesses import fingerprint
from assistant_bench.messages import InputError
from support import GENERATION, MODELS_FILE, make_system


def make_config(**overrides: Any) -> SystemConfig:
    fields: dict[str, Any] = {
        'model': 'acme-large',
        'effort': 'medium',
        'display_name': 'Acme Large',
    }
    return SystemConfig(**(fields | overrides))


class TestPrice:
    @pytest.mark.parametrize(
        ('writes', 'rate', 'expected'),
        [(0, None, 0.00592), (100, 2.5, 0.00597), (100, None, None)],
        ids=['cache-read', 'priced-cache-write', 'unknown-cache-write-rate'],
    )
    def test_cost_bills_each_measured_cache_category_at_its_declared_rate(
        self, writes: int, rate: float | None, expected: float | None
    ) -> None:
        price = Price(input=2.0, output=10.0, cache_read=0.2, cache_write=rate)

        cost = price.cost(
            input_tokens=1_000,
            cached_tokens=600,
            cache_write_tokens=writes,
            output_tokens=500,
        )

        assert cost == (pytest.approx(expected) if expected is not None else None)

    @pytest.mark.parametrize('field', ['input', 'output', 'cache_read', 'cache_write'])
    @pytest.mark.parametrize(
        'bad_rate',
        [
            pytest.param(-0.1, id='negative'),
            pytest.param(float('nan'), id='nan'),
            pytest.param(float('inf'), id='inf'),
        ],
    )
    def test_rejects_negative_or_non_finite_rates(
        self, field: str, bad_rate: float
    ) -> None:
        fields: dict[str, float] = {
            'input': 2.0,
            'output': 10.0,
            'cache_read': 0.2,
            'cache_write': 2.5,
        }

        with pytest.raises(ValueError):
            Price.model_validate(fields | {field: bad_rate})


class TestLoadModels:
    def test_reads_the_model_catalog_file(
        self, models: dict[str, CatalogModel]
    ) -> None:
        loaded = load_models(MODELS_FILE)

        assert loaded == models
        assert loaded['acme-large'].route == 'acme/large'
        assert loaded['acme-bare'].route is None
        assert loaded['acme-bare'].efforts is None
        assert loaded['acme-bare'].price is None

    @pytest.mark.parametrize(
        ('document', 'message'),
        [
            pytest.param(
                '[acme',
                '`models.toml` is not valid TOML: ',
                id='malformed-toml',
            ),
            pytest.param(
                """\
                ["acme-extra"]
                vendor = "acme"
                apis = ["openai-chat-completions"]
                context_window = 8192
                max_output_tokens = 64
                unknown = true
                """,
                '`models.toml`: `acme-extra.unknown`: Extra inputs are not permitted.',
                id='extra-field',
            ),
            pytest.param(
                """\
                ["acme-full"]
                vendor = "acme"
                apis = ["openai-chat-completions"]
                context_window = 8192
                max_output_tokens = 8192
                """,
                '`models.toml`: `acme-full`: `max_output_tokens` must be less than '
                '`context_window`.',
                id='max-output-reaches-context',
            ),
            pytest.param(
                """\
                ["acme-dup-api"]
                vendor = "acme"
                apis = ["openai-responses", "openai-responses"]
                context_window = 8192
                max_output_tokens = 64
                """,
                '`models.toml`: `acme-dup-api`: `apis` must not repeat entries.',
                id='duplicate-apis',
            ),
            pytest.param(
                """\
                ["acme-dup-effort"]
                vendor = "acme"
                apis = ["openai-responses"]
                context_window = 8192
                max_output_tokens = 64
                efforts = ["low", "low"]
                """,
                '`models.toml`: `acme-dup-effort`: `efforts` must not repeat entries.',
                id='duplicate-efforts',
            ),
            pytest.param(
                """\
                ["acme-unknown-api"]
                vendor = "acme"
                apis = ["google-generate-content"]
                context_window = 8192
                max_output_tokens = 64
                """,
                '`models.toml`: `acme-unknown-api.apis.0`: Input should be ',
                id='unsupported-api',
            ),
            pytest.param(
                """\
                ["acme-neg-price"]
                vendor = "acme"
                apis = ["openai-chat-completions"]
                context_window = 8192
                max_output_tokens = 64
                price = { input = -1.0, output = 1.0, cache_read = 0.0 }
                """,
                '`models.toml`: `acme-neg-price.price.input`: Input should be '
                'greater than or equal to 0.',
                id='negative-price',
            ),
            pytest.param(
                """\
                ["acme-nan-price"]
                vendor = "acme"
                apis = ["openai-chat-completions"]
                context_window = 8192
                max_output_tokens = 64
                price = { input = 1.0, output = nan, cache_read = 0.0 }
                """,
                '`models.toml`: `acme-nan-price.price.output`: Input should be a '
                'finite number.',
                id='nan-price',
            ),
            pytest.param(
                """\
                ["acme-inf-price"]
                vendor = "acme"
                apis = ["openai-chat-completions"]
                context_window = 8192
                max_output_tokens = 64
                price = { input = 1, output = 2, cache_read = 0, cache_write = inf }
                """,
                '`models.toml`: `acme-inf-price.price.cache_write`: Input should be a '
                'finite number.',
                id='inf-price',
            ),
        ],
    )
    def test_rejects_an_invalid_catalog_document(
        self, document: str, message: str
    ) -> None:
        with pytest.raises(InputError) as error:
            parse_models(textwrap.dedent(document))

        assert str(error.value).startswith(message)


class TestSystemAlias:
    @pytest.mark.parametrize(
        ('fields', 'reason'),
        [
            ({'harness': 'codex'}, 'must be set together'),
            ({'version': '1.2.3'}, 'must be set together'),
            ({'harness': 'codex', 'version': 'latest'}, 'pattern'),
            ({'harness': 'codex', 'version': '../1.2.3'}, 'pattern'),
            ({'harness': '', 'version': '1.2.3'}, 'at least 1 character'),
            ({'harness': '   ', 'version': '1.2.3'}, 'at least 1 character'),
            ({'prompt': '   '}, 'at least 1 character'),
            (
                {
                    'prompt': 'prompts/codex.txt',
                    'harness': 'codex',
                    'version': '1.2.3',
                },
                'cannot be set together',
            ),
            ({'prompt': 'prompts/codex.txt', 'condition': 'default'}, 'reserved'),
        ],
        ids=[
            'missing-version',
            'missing-harness',
            'unpinned-version',
            'path-version',
            'empty-harness',
            'blank-harness',
            'blank-prompt',
            'agent-with-prompt',
            'default-condition',
        ],
    )
    def test_rejects_an_invalid_family_configuration(
        self, fields: dict[str, Any], reason: str
    ) -> None:
        required = {
            'model_effort': 'large',
            'condition': 'installed',
            'display_name': 'Acme Installed',
        }

        with pytest.raises(ValueError, match=reason):
            SystemAlias.model_validate(required | fields)

    def test_strips_whitespace_around_prompt_path(self) -> None:
        alias = SystemAlias(
            model_effort='large',
            condition='prompted',
            prompt='  prompts/claude-code.txt  ',
            display_name='Acme Instructions',
        )

        assert alias.prompt == 'prompts/claude-code.txt'

    @pytest.mark.parametrize('condition', ['default', 'v2'])
    def test_allows_rekeying_a_canonical_configuration(self, condition: str) -> None:
        alias = SystemAlias(
            model_effort='large',
            condition=condition,
            display_name='Acme Large v2',
        )

        assert alias.prompt is None
        assert alias.harness is None
        assert alias.condition == condition


class TestLoadSystems:
    def test_resolves_each_table(
        self, models: dict[str, CatalogModel], tmp_path: Path
    ) -> None:
        path = tmp_path / 'systems.toml'
        path.write_text(
            textwrap.dedent(
                """\
                [large]
                model = "acme-large"
                effort = "medium"
                display_name = "Acme Large"

                [small]
                model = "acme-small"
                display_name = "Acme Small"

                [bare]
                model = "acme-bare"
                display_name = "Acme Bare"
                """
            )
        )

        systems = load_systems(models, path)

        assert {name: system.route for name, system in systems.items()} == {
            'large': 'acme/large',
            'small': 'acme/small',
            'bare': 'acme-bare',
        }

    def test_rejects_two_systems_sharing_a_display_name(
        self, models: dict[str, CatalogModel], tmp_path: Path
    ) -> None:
        path = tmp_path / 'systems.toml'
        path.write_text(
            textwrap.dedent(
                """\
                [large]
                model = "acme-large"
                effort = "medium"
                display_name = "Acme Large"

                [large-high]
                model = "acme-large"
                effort = "high"
                display_name = "Acme Large"
                """
            )
        )

        with pytest.raises(InputError) as error:
            load_systems(models, path)

        assert str(error.value) == (
            'Systems `large` and `large-high` share the display name `Acme Large`. '
            'Set a distinct `display_name`.'
        )

    def test_rejects_two_keys_for_one_model_and_effort(
        self, models: dict[str, CatalogModel]
    ) -> None:
        document = textwrap.dedent(
            """\
            [large]
            model = "acme-large"
            effort = "medium"
            display_name = "Acme Large"

            [other]
            model = "acme-large"
            effort = "medium"
            display_name = "Other"
            """
        )

        with pytest.raises(InputError, match='same model and effort'):
            parse_systems(models, document, GENERATION)

    @pytest.mark.parametrize(
        ('document', 'message'),
        [
            pytest.param(
                """\
                [large]
                model = "acme-large"
                display_name = "Acme Large"

                [broken]
                effort = "low"
                display_name = "Broken"
                """,
                '`systems.toml`: `broken.model`: Field required.',
                id='invalid-table',
            ),
            pytest.param(
                """\
                [large]
                model = "acme-large"
                display_name = " "
                """,
                '`systems.toml`: `large.display_name`: String should have at least 1 '
                'character.',
                id='blank-display-name',
            ),
            pytest.param(
                """\
                [large]
                model = "acme-large"
                display_name = "Large"
                prompt = "prompts/codex.txt"
                """,
                '`systems.toml`: `large.prompt`: Extra inputs are not permitted.',
                id='family-prompt',
            ),
            pytest.param(
                '[large',
                '`systems.toml` is not valid TOML: ',
                id='malformed-toml',
            ),
        ],
    )
    def test_names_the_file_and_field_that_fail_to_validate(
        self,
        models: dict[str, CatalogModel],
        tmp_path: Path,
        document: str,
        message: str,
    ) -> None:
        path = tmp_path / 'systems.toml'
        path.write_text(textwrap.dedent(document))

        with pytest.raises(InputError) as error:
            load_systems(models, path)

        assert str(error.value).startswith(message)

    def test_committed_systems_resolve_against_the_catalog(self) -> None:
        systems = load_systems()

        assert {name: system.display_name for name, system in systems.items()} == {
            'opus-5.5-high': 'Claude Opus 5.5 · High',
            'sonnet-5.5-high': 'Claude Sonnet 5.5 · High',
            'haiku-5.5-high': 'Claude Haiku 5.5 · High',
            'gpt-6-luna-high': 'GPT-6 Luna · High',
            'gpt-6.1-terra-high': 'GPT-6.1 Terra · High',
            'gpt-6.2-astra-high': 'GPT-6.2 Astra · High',
            'gpt-6.3-astra-high': 'GPT-6.3 Astra · High',
            'gpt-6.2-sol-high': 'GPT-6.2 Sol · High',
            'gemini-4-neon-high': 'Gemini 4 Neon · High',
            'gemini-4-hydrogen-high': 'Gemini 4 Hydrogen · High',
            'deepseek-v4.1-flash-1017-high': 'DeepSeek V4.1 Flash 1017 · High',
            'kimi-k3.1-pro-high': 'Kimi K3.1 Pro · High',
        }
        assert {system.effort for system in systems.values()} == {'high'}
        assert {
            name for name, system in systems.items() if system.api == 'openai-responses'
        } == {
            'gpt-6-luna-high',
            'gpt-6.1-terra-high',
            'gpt-6.2-astra-high',
            'gpt-6.3-astra-high',
            'gpt-6.2-sol-high',
        }
        native = systems['opus-5.5-high']
        assert (
            native.api,
            native.route,
            native.max_output_tokens,
            native.context_window,
        ) == ('anthropic-messages', 'claude-opus-5-5', 128000, 1000000)
        assert systems['kimi-k3.1-pro-high'].route == 'local_v2/Kimi-K3.1-Pro'


class TestResolveSystem:
    def test_resolves_native_capacities_from_catalog_metadata(
        self, models: dict[str, CatalogModel]
    ) -> None:
        config = make_config(api='anthropic-messages', effort='high')

        resolved = resolve_system('native', config, models, GENERATION)

        assert resolved == make_system(
            name='native',
            api='anthropic-messages',
            effort='high',
            supported_apis=(
                'openai-chat-completions',
                'openai-responses',
                'anthropic-messages',
            ),
        )

    @pytest.mark.parametrize(
        ('model', 'effort', 'expected_route'),
        [
            ('acme-bare', None, 'acme-bare'),
            ('acme-large', 'medium', 'acme/large'),
        ],
        ids=['default-bare-route', 'explicit-route-override'],
    )
    def test_defaults_route_to_model_key_unless_overridden(
        self,
        models: dict[str, CatalogModel],
        model: str,
        effort: str | None,
        expected_route: str,
    ) -> None:
        config = make_config(model=model, effort=effort)

        system = resolve_system('x', config, models, GENERATION)

        assert system.route == expected_route

    @pytest.mark.parametrize(
        ('model', 'effort', 'expected'),
        [
            ('acme-large', 'high', 'high'),
            ('local-model', None, None),
        ],
        ids=['accepted-effort', 'no-effort-rules'],
    )
    def test_resolves_the_effort_the_model_accepts(
        self,
        models: dict[str, CatalogModel],
        model: str,
        effort: str | None,
        expected: str | None,
    ) -> None:
        config = make_config(model=model, effort=effort)

        system = resolve_system('x', config, models, GENERATION)

        assert system.effort == expected

    @pytest.mark.parametrize(
        ('model_update', 'config_update'),
        [
            ({'price': None}, {}),
            ({}, {'display_name': 'Other label'}),
            ({'vendor': 'other'}, {}),
            ({'route': 'alt/acme-large'}, {}),
        ],
        ids=['price', 'display-name', 'vendor', 'route'],
    )
    def test_keeps_the_fingerprint_when_only_public_metadata_or_route_changes(
        self,
        models: dict[str, CatalogModel],
        model_update: dict[str, Any],
        config_update: dict[str, str],
    ) -> None:
        original = make_config()
        changed = models | {
            'acme-large': models['acme-large'].model_copy(update=model_update)
        }

        system = resolve_system(
            'large', original.model_copy(update=config_update), changed, GENERATION
        )

        assert fingerprint(system) == fingerprint(
            resolve_system('large', original, models, GENERATION)
        )

    @pytest.mark.parametrize(
        ('price', 'expected'),
        [
            pytest.param(
                Price(input=0.0, output=0.0, cache_read=0.0, cache_write=0.0),
                None,
                id='all-zero',
            ),
            pytest.param(
                Price(input=0.0, output=0.0, cache_read=0.0, cache_write=1.0),
                None,
                id='zero-base-rates',
            ),
            pytest.param(
                Price(input=2.0, output=10.0, cache_read=0.2, cache_write=0.0),
                Price(input=2.0, output=10.0, cache_read=0.2, cache_write=0.0),
                id='zero-cache-write-stays-priced',
            ),
        ],
    )
    def test_normalizes_zero_priced_models_to_unpriced(
        self,
        models: dict[str, CatalogModel],
        price: Price,
        expected: Price | None,
    ) -> None:
        configured = models | {
            'local-model': models['local-model'].model_copy(update={'price': price})
        }

        system = resolve_system(
            'local',
            make_config(model='local-model', effort=None),
            configured,
            GENERATION,
        )

        assert system.route == 'local/model'
        assert system.vendor == 'other'
        assert system.price == expected

    @pytest.mark.parametrize(
        ('config', 'message'),
        [
            (
                make_config(model='acme-huge'),
                'System `x`: model `acme-huge` is not in `models.toml`. Check it '
                'against `acme-large`, `acme-bare`.',
            ),
            (
                make_config(model='zeta'),
                'System `x`: model `zeta` is not in `models.toml`.',
            ),
            (
                make_config(model='local-model', effort='low'),
                'System `x`: the model takes no effort.',
            ),
            (
                make_config(effort=None),
                'System `x`: the model requires an effort.',
            ),
            (
                make_config(effort='max'),
                'System `x`: effort `max` is not one of `low`, `medium`, `high`.',
            ),
            (
                make_config(model='acme-small', api='anthropic-messages', effort=None),
                'System `x`: API `anthropic-messages` is not one of '
                '`openai-chat-completions`.',
            ),
        ],
        ids=[
            'unknown-model-near-a-key',
            'unknown-model',
            'effort-for-a-model-without-one',
            'missing-effort',
            'unoffered-effort',
            'unlisted-api',
        ],
    )
    def test_rejects_what_the_catalog_does_not_offer(
        self, models: dict[str, CatalogModel], config: SystemConfig, message: str
    ) -> None:
        with pytest.raises(InputError) as error:
            resolve_system('x', config, models, GENERATION)

        assert str(error.value) == message

    def test_rejects_native_messages_without_effort_rules(
        self, models: dict[str, CatalogModel]
    ) -> None:
        configured = models | {
            'acme-large': models['acme-large'].model_copy(update={'efforts': None})
        }
        config = make_config(api='anthropic-messages', effort=None)

        with pytest.raises(InputError) as error:
            resolve_system('x', config, configured, GENERATION)

        assert str(error.value) == (
            "System `x`: native Messages requires the catalog model's effort rules."
        )


class TestResolveAlias:
    def test_checks_the_family_api_against_the_catalog_model(
        self, models: dict[str, CatalogModel], tmp_path: Path
    ) -> None:
        base = resolve_system(
            'small', make_config(model='acme-small', effort=None), models, GENERATION
        )
        alias = SystemAlias(
            model_effort='small',
            condition='installed',
            display_name='Acme Codex',
            harness='codex',
            version='1.2.3',
            api='openai-responses',
        )

        with pytest.raises(
            InputError,
            match='API `openai-responses` is not one of `openai-chat-completions`',
        ):
            resolve_alias('installed', alias, base, prompt_root=tmp_path)

    def test_reads_a_family_relative_system_prompt(self, tmp_path: Path) -> None:
        prompt_file = tmp_path / 'prompts' / 'claude-code.txt'
        prompt_file.parent.mkdir(parents=True)
        prompt_file.write_text('\n# Instructions\n\nBe direct.\n\n')
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='prompted',
            prompt='prompts/claude-code.txt',
            display_name='Acme Instructions',
        )

        system = resolve_alias('instructed', alias, base, prompt_root=tmp_path)

        assert system.prompt == '# Instructions\n\nBe direct.'
        assert base.prompt is None

    @pytest.mark.parametrize(
        ('prompt', 'setup', 'message'),
        [
            pytest.param(
                '/etc/hosts',
                None,
                "System `x`: prompt `/etc/hosts` must be a path inside the family's "
                'directory.',
                id='absolute-path',
            ),
            pytest.param(
                '../outside.txt',
                None,
                'System `x`: prompt `../outside.txt` must be a path inside the '
                "family's directory.",
                id='parent-traversal',
            ),
            pytest.param(
                'prompts/escape.txt',
                'symlink',
                'System `x`: prompt `prompts/escape.txt` must stay inside the '
                "family's directory.",
                id='symlink-escape',
            ),
            pytest.param(
                'prompts/missing.txt',
                None,
                'System `x`: prompt file `prompts/missing.txt` does not exist.',
                id='missing-file',
            ),
            pytest.param(
                'prompts',
                None,
                'System `x`: prompt file `prompts` does not exist.',
                id='directory-path',
            ),
            pytest.param(
                'prompts/empty.txt',
                'empty',
                'System `x`: prompt file `prompts/empty.txt` is empty.',
                id='empty-file',
            ),
            pytest.param(
                'prompts/blank.txt',
                'whitespace',
                'System `x`: prompt file `prompts/blank.txt` is empty.',
                id='whitespace-only-file',
            ),
        ],
    )
    def test_rejects_an_invalid_or_unavailable_prompt(
        self,
        tmp_path: Path,
        prompt: str,
        setup: str | None,
        message: str,
    ) -> None:
        family_dir = tmp_path / 'family'
        prompts_dir = family_dir / 'prompts'
        prompts_dir.mkdir(parents=True)
        if setup == 'symlink':
            outside = tmp_path / 'outside.txt'
            outside.write_text('Secret.\n')
            (prompts_dir / 'escape.txt').symlink_to(outside)
        elif setup == 'empty':
            (prompts_dir / 'empty.txt').write_text('')
        elif setup == 'whitespace':
            (prompts_dir / 'blank.txt').write_text(' \n\t ')
        base = make_system()
        alias = SystemAlias(
            model_effort=base.name,
            condition='prompted',
            prompt=prompt,
            display_name='Acme Instructions',
        )

        with pytest.raises(InputError) as error:
            resolve_alias('x', alias, base, prompt_root=family_dir)

        assert str(error.value) == message

    def test_rejects_native_messages_without_effort_rules(self, tmp_path: Path) -> None:
        base = make_system(
            effort=None,
            supported_apis=('openai-chat-completions', 'anthropic-messages'),
        )
        alias = SystemAlias(
            model_effort=base.name,
            condition='installed',
            display_name='Acme Claude Code',
            harness='claude-code',
            version='2.1.319',
            api='anthropic-messages',
        )

        with pytest.raises(
            InputError,
            match="native Messages requires the catalog model's effort rules",
        ):
            resolve_alias('installed', alias, base, prompt_root=tmp_path)
