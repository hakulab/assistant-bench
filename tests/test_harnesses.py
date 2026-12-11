import dataclasses
from importlib import metadata
from typing import Any

import pytest

from assistant_bench.catalog import SystemIdentity
from assistant_bench.generation import Generation
from assistant_bench.harnesses import (
    HARNESSES,
    GenerationSpec,
    fingerprint,
    generation_spec,
    identity as harness_identity,
    options,
    pool_digest,
    prompt_digest,
    resolve_pool_digest,
    spec_diff,
)
from support import make_generation, make_system


class TestFingerprint:
    @pytest.mark.parametrize(
        'change',
        [{'messages_protocol': 2}, {'anthropic_api_version': '2026-10-21'}],
        ids=['messages-protocol', 'api-version'],
    )
    @pytest.mark.parametrize('harness', ['generate', 'terminus-2'])
    def test_native_versions_invalidate_only_messages_outputs(
        self, change: dict[str, Any], harness: str
    ) -> None:
        versions = make_generation()
        changed = versions.model_copy(update=change)
        native = make_system(
            api='anthropic-messages',
            harness=harness,
            generation=versions,
        )
        other = make_system(harness=harness, generation=versions)

        assert fingerprint(
            native.model_copy(update={'generation': changed})
        ) != fingerprint(native)
        assert fingerprint(
            other.model_copy(update={'generation': changed})
        ) == fingerprint(other)

    def test_captured_identity_stays_stable_when_the_runtime_changes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        generate = make_system()
        terminal = make_system(harness='terminus-2')
        before = (fingerprint(generate), fingerprint(terminal))

        def version(name: str) -> str:
            return '999.0.0'

        monkeypatch.setattr(metadata, 'version', version)

        after = (fingerprint(generate), fingerprint(terminal))

        assert after == before

    @pytest.mark.parametrize(
        ('changed', 'expected'),
        [
            pytest.param(
                make_generation(protocol=2, harbor='0.24.0'),
                (True, True),
                id='protocol',
            ),
            pytest.param(
                make_generation(protocol=1, harbor='0.25.0'),
                (False, True),
                id='harbor',
            ),
        ],
    )
    def test_versions_invalidate_only_the_outputs_they_shape(
        self, changed: Generation, expected: tuple[bool, bool]
    ) -> None:
        base = make_generation(protocol=1, harbor='0.24.0')

        differences = tuple(
            fingerprint(make_system(harness=harness, generation=base))
            != fingerprint(make_system(harness=harness, generation=changed))
            for harness in ('generate', 'terminus-2')
        )

        assert differences == expected

    def test_hashes_the_identity_of_a_system_under_any_name(self) -> None:
        assert fingerprint(make_system()) == '167477b36709c50e'
        assert fingerprint(make_system(name='x')) == '167477b36709c50e'
        assert fingerprint(make_system(display_name='x')) == '167477b36709c50e'
        assert fingerprint(make_system(vendor='other')) == '167477b36709c50e'
        assert fingerprint(make_system(route='acme/other')) == '167477b36709c50e'

    @pytest.mark.parametrize(
        ('base', 'change', 'changes'),
        [
            pytest.param({}, {'model': 'acme-other'}, True, id='model'),
            pytest.param({}, {'route': 'acme/large-2'}, False, id='route'),
            pytest.param({}, {'effort': 'high'}, True, id='effort'),
            pytest.param({}, {'prompt': 'Be brief.'}, True, id='prompt'),
            pytest.param({}, {'harness': 'terminus-2'}, True, id='harness'),
            pytest.param({}, {'max_output_tokens': 128}, True, id='output'),
            pytest.param({}, {'api': 'openai-responses'}, True, id='api'),
            pytest.param(
                {'harness': 'terminus-2'},
                {'context_window': 16384},
                True,
                id='terminus-context',
            ),
            pytest.param({}, {'context_window': 16384}, False, id='context'),
            pytest.param(
                {'harness': 'codex', 'version': '1.2.3'},
                {'version': '1.2.4'},
                True,
                id='installed-version',
            ),
        ],
    )
    def test_changes_only_with_what_shapes_the_requests(
        self, base: dict[str, str], change: dict[str, str | int], changes: bool
    ) -> None:
        before = make_system(**base)

        after = make_system(**(base | change))

        assert (fingerprint(after) != fingerprint(before)) is changes

    def test_hashes_every_kwarg_the_harness_builds(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        system = make_system()
        before = fingerprint(system)

        def tuned(identity: SystemIdentity) -> dict[str, Any]:
            return options.generate(identity) | {'top_k': 40}

        monkeypatch.setitem(
            HARNESSES,
            'generate',
            dataclasses.replace(HARNESSES['generate'], options=tuned),
        )

        after = fingerprint(system)

        assert after != before


class TestGenerationSpec:
    def test_hashes_prompt_text_into_prompt_digest(self) -> None:
        bare = generation_spec(make_system(prompt=None))
        prompted = generation_spec(make_system(prompt='Be brief.'))

        assert 'system_prompt' not in bare.options
        assert bare.options['prompt_digest'] is None
        assert prompted.options['prompt_digest'] == prompt_digest('Be brief.')
        assert 'Be brief.' not in prompted.model_dump_json()

    def test_ignores_configured_spec_paths_when_hashing_and_diffing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        high = generation_spec(make_system(effort='high'))
        low = generation_spec(make_system(effort='low'))

        assert pool_digest(high) != pool_digest(low)
        assert spec_diff(high, low) == 'options.effort: "high" -> "low"'

        monkeypatch.setattr(harness_identity, 'IGNORED_SPEC_PATHS', ('options.effort',))

        assert pool_digest(high) == pool_digest(low)
        assert spec_diff(high, low) == ''

    def test_resolves_pool_digest_from_spec_before_fallback_fingerprint(self) -> None:
        spec = GenerationSpec(
            harness='generate',
            model='acme-large',
            version='1',
            options={'api': 'openai-chat-completions', 'effort': 'high'},
        )
        assert resolve_pool_digest(spec=spec, fingerprint='stale') == pool_digest(spec)
        assert resolve_pool_digest(spec=None, fingerprint='legacy') == 'legacy'
        assert resolve_pool_digest(spec=None, fingerprint=None) is None

    def test_spec_diff_handles_nested_dicts_absent_keys_bools_and_ignored_paths(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = GenerationSpec(
            harness='generate',
            model='acme-large',
            version='1',
            options={
                'api': 'openai-chat-completions',
                'effort': 'high',
                'flag': True,
                'removed': 'old',
                'nested': {'a': 1, 'b': 2, 'c': 3},
            },
        )
        after = GenerationSpec(
            harness='generate',
            model='acme-large',
            version='1',
            options={
                'api': 'openai-chat-completions',
                'effort': 'low',
                'flag': 1,
                'added': 'new',
                'nested': {'a': 2, 'b': 2, 'd': 4},
            },
        )

        assert spec_diff(before, after) == (
            'options.added: <absent> -> "new", '
            'options.effort: "high" -> "low", '
            'options.flag: true -> 1, '
            'options.nested.a: 1 -> 2, '
            'options.nested.c: 3 -> <absent>, '
            'options.nested.d: <absent> -> 4, '
            'options.removed: "old" -> <absent>'
        )

        monkeypatch.setattr(
            harness_identity,
            'IGNORED_SPEC_PATHS',
            ('options.effort', 'options.nested.a'),
        )
        assert spec_diff(before, after) == (
            'options.added: <absent> -> "new", '
            'options.flag: true -> 1, '
            'options.nested.c: 3 -> <absent>, '
            'options.nested.d: <absent> -> 4, '
            'options.removed: "old" -> <absent>'
        )
        same_after_ignore = GenerationSpec(
            harness='generate',
            model='acme-large',
            version='1',
            options={
                'api': 'openai-chat-completions',
                'effort': 'low',
                'flag': True,
                'removed': 'old',
                'nested': {'a': 99, 'b': 2, 'c': 3},
            },
        )
        assert pool_digest(before) == pool_digest(same_after_ignore)
        assert spec_diff(before, same_after_ignore) == ''
