import asyncio
import json
from pathlib import Path
from typing import Literal
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
from harbor.agents.installed.claude_code import ClaudeCode as HarborClaudeCode
from harbor.agents.installed.codex import Codex as HarborCodex
from harbor.agents.options import InstalledAgentOptions, cli_annotation, env_annotation
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from assistant_bench.artifacts import audit_trial
from assistant_bench.harnesses import agent_kwargs, fingerprint
from assistant_bench.harnesses.installed import ClaudeCode, Codex, discard_session_keys
from assistant_bench.messages import InputError
from assistant_bench.state import State
from support import (
    StubEndpoint,
    accounted_trial,
    make_system,
    message,
    message_stream,
    response,
    response_stream,
)


class TestInstalled:
    @pytest.mark.parametrize(
        'agent_type', [ClaudeCode, Codex], ids=['claude-code', 'codex']
    )
    def test_refuses_nonlocal_context_before_installation(
        self,
        logs_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        agent_type: type[ClaudeCode] | type[Codex],
    ) -> None:
        claude = agent_type is ClaudeCode
        system = make_system(
            api='anthropic-messages' if claude else 'openai-responses',
            harness='claude-code' if claude else 'codex',
            version='1.2.3',
        )
        agent = agent_type(logs_dir=logs_dir, **agent_kwargs(system))
        environment = AsyncMock(spec=BaseEnvironment)
        download = Mock()
        monkeypatch.setattr(
            'assistant_bench.harnesses.installed.check_local_context',
            AsyncMock(side_effect=ValueError('context refused')),
        )
        monkeypatch.setattr(
            'assistant_bench.harnesses.installed.cache.artifact', download
        )

        with pytest.raises(ValueError, match='context refused'):
            asyncio.run(agent.install(environment))

        download.assert_not_called()
        environment.exec.assert_not_awaited()
        environment.upload_file.assert_not_awaited()

    @pytest.mark.parametrize(
        ('agent_type', 'parent_type', 'api', 'harness', 'prefix'),
        [
            (
                ClaudeCode,
                HarborClaudeCode,
                'anthropic-messages',
                'claude-code',
                'anthropic/',
            ),
            (Codex, HarborCodex, 'openai-responses', 'codex', 'openai/'),
        ],
        ids=['claude-code', 'codex'],
    )
    @pytest.mark.parametrize('cancelled', [False, True], ids=['finished', 'cancelled'])
    def test_records_each_completed_response_and_keeps_endpoint_credentials_on_the_host(
        self,
        private_state: State,
        endpoint: StubEndpoint,
        logs_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        agent_type: type[ClaudeCode] | type[Codex],
        parent_type: type[HarborClaudeCode] | type[HarborCodex],
        api: str,
        harness: str,
        prefix: str,
        cancelled: bool,
    ) -> None:
        system = make_system(
            api=api,
            harness=harness,
            version='1.2.3',
        )
        payload = message() if harness == 'claude-code' else response()
        stream = (
            message_stream(payload)
            if harness == 'claude-code'
            else response_stream(payload)
        )
        endpoint.streams = [stream, stream]
        agent = agent_type(
            logs_dir=logs_dir,
            model_name=prefix + system.route,
            extra_env=endpoint.env,
            **agent_kwargs(system),
        )
        agent.binary_sha256 = 'binary-digest'
        environment = AsyncMock(spec=BaseEnvironment)
        if cancelled:
            environment.download_dir.side_effect = OSError('The container stopped.')
        context = AgentContext()
        received_keys: list[str | None] = []

        async def run(
            self: HarborClaudeCode | HarborCodex,
            instruction: str,
            environment: BaseEnvironment,
            context: AgentContext,
        ) -> None:
            access = self.model_connection
            received_keys.append(access.api_key)
            assert access.execution_base_url is not None
            url = access.execution_base_url.replace('host.docker.internal', '127.0.0.1')
            suffix = '/v1/messages' if harness == 'claude-code' else '/responses'
            async with httpx2.AsyncClient() as client:
                for _ in range(2):
                    reply = await client.post(
                        url + suffix,
                        json={'model': access.model_id, 'stream': True},
                        headers={'Authorization': f'Bearer {access.api_key}'},
                    )
                    assert reply.status_code == 200
            if cancelled:
                raise asyncio.CancelledError

        def populate(
            self: HarborClaudeCode | HarborCodex, context: AgentContext
        ) -> None:
            context.n_input_tokens = 999
            context.cost_usd = 999

        monkeypatch.setattr(parent_type, 'run', run)
        monkeypatch.setattr(parent_type, 'populate_context_post_run', populate)

        with accounted_trial(
            private_state,
            system=system.name,
            fingerprint=fingerprint(system),
            trial=logs_dir.parent.name,
        ) as recorder:
            if cancelled:
                with pytest.raises(asyncio.CancelledError):
                    asyncio.run(agent.run('Write the greeting.', environment, context))
            else:
                asyncio.run(agent.run('Write the greeting.', environment, context))

        assert received_keys[0] and received_keys[0] != 'test-key'
        assert context.n_input_tokens == (260 if harness == 'claude-code' else 240)
        assert context.n_output_tokens == 80
        assert context.metadata is not None
        assert context.metadata['cache_write_tokens'] == (
            20 if harness == 'claude-code' else 0
        )
        assert context.metadata['binary_sha256'] == 'binary-digest'
        attempt = recorder.attempt()
        assert attempt is not None
        assert attempt.system == system.name
        assert attempt.fingerprint == fingerprint(system)
        assert all(usage and usage.output_tokens == 40 for usage in attempt.responses)
        assert len(attempt.responses) == 2
        environment.download_dir.assert_awaited_once()
        assert all(
            request.headers['authorization'] == 'Bearer test-key'
            for request in endpoint.requests
        )

    @pytest.mark.parametrize(
        'agent_type', [ClaudeCode, Codex], ids=['claude-code', 'codex']
    )
    def test_options_explicitly_disable_every_environment_fallback(
        self, agent_type: type[ClaudeCode] | type[Codex]
    ) -> None:
        claude = agent_type is ClaudeCode
        system = make_system(
            api='anthropic-messages' if claude else 'openai-responses',
            harness='claude-code' if claude else 'codex',
            version='1.2.3',
        )
        configured = agent_kwargs(system)
        fallbacks = {
            name
            for name, field in agent_type.options_model.model_fields.items()
            if any(
                item is not None and item.fallback is not None
                for item in (cli_annotation(field), env_annotation(field))
            )
        }

        options = agent_type.parse_options(configured)

        assert isinstance(options, InstalledAgentOptions)
        assert options.disable_web_search
        assert fallbacks <= configured.keys()
        assert options.version == '1.2.3'

    @pytest.mark.parametrize(
        'agent_type', [ClaudeCode, Codex], ids=['claude-code', 'codex']
    )
    def test_defaults_binary_digest_and_resolves_claude_output_limit_env(
        self, logs_dir: Path, agent_type: type[ClaudeCode] | type[Codex]
    ) -> None:
        claude = agent_type is ClaudeCode
        system = make_system(
            api='anthropic-messages' if claude else 'openai-responses',
            harness='claude-code' if claude else 'codex',
            version='1.2.3',
            max_output_tokens=16384,
            context_window=131072,
        )

        agent = agent_type(logs_dir=logs_dir, **agent_kwargs(system))

        assert agent.binary_sha256 is None
        if claude:
            assert agent.resolve_env_vars() == {
                'CLAUDE_CODE_MAX_OUTPUT_TOKENS': '16384'
            }


class TestDiscardSessionKeys:
    def test_removes_only_recognized_controls_and_remembers_their_credentials(
        self,
        private_state: State,
        logs_dir: Path,
    ) -> None:
        peers = ('a1' * 16, 'b2' * 16)
        digest = 'c' * 64
        credentials = {
            f'27.{digest}.key': {'peerToken': peers[0]},
            f'28.{digest}.key.tmp.cafe': {
                'peerToken': peers[1],
                'procStart': 'example-start',
                'procStartFt': 'example-file-time',
                'pidDomain': 'example-domain',
            },
        }
        unknown: dict[str, object] = {
            'unrelated.key': {'peerToken': peers[0]},
            f'31.{digest}.key': {'peerToken': peers[0], 'extra': 'keep'},
            f'32.{digest}.key': {'peerToken': peers[0], 'procStart': 123},
            f'33.{digest}.key': {'peerToken': 'not-a-peer-token'},
            f'34.{digest}.key': [{'peerToken': peers[0]}],
            f'35.{digest}.key': {'procStart': 'missing-peer-token'},
            f'36.{digest.upper()}.key': {'peerToken': peers[0]},
            f'٣٧.{digest}.key': {'peerToken': peers[0]},
            f'38.{digest}.key.tmp.unknown': {'peerToken': peers[0]},
        }
        preserved = {
            f'sessions/sessions/{name}': json.dumps(value)
            for name, value in unknown.items()
        } | {
            f'sessions/sessions/39.{digest}.key': '{not-json',
            f'sessions/sessions/40.{digest}.key/readme.txt': 'A directory, kept.\n',
            'sessions/projects/-app/example.jsonl': '{"type":"assistant"}\n',
            'reflected.txt': f'Reflected control credential: {peers[0]}\n',
        }
        for relative, content in preserved.items():
            path = logs_dir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        for name, value in credentials.items():
            path = logs_dir / 'sessions' / 'sessions' / name
            path.write_text(json.dumps(value))

        with accounted_trial(private_state) as recorder:
            discard_session_keys(logs_dir, recorder)

        assert all(
            not (logs_dir / 'sessions' / 'sessions' / name).exists()
            for name in credentials
        )
        assert all(
            (logs_dir / path).read_text() == value for path, value in preserved.items()
        )
        remembered = all(peer in recorder.secrets() for peer in peers)
        assert remembered
        with pytest.raises(InputError, match='known credential'):
            audit_trial(logs_dir, set(recorder.secrets()))

    @pytest.mark.parametrize('link', ['logs', 'sessions', 'runtime', 'key'])
    def test_does_not_follow_session_control_symlinks(
        self,
        private_state: State,
        tmp_path: Path,
        link: Literal['logs', 'sessions', 'runtime', 'key'],
    ) -> None:
        logs = tmp_path / 'logs'
        logs.mkdir()
        peer = 'a1' * 16
        key = f'27.{"c" * 64}.key'
        external = tmp_path / 'external'
        external.mkdir()
        credential = json.dumps({'peerToken': peer})
        target = (
            external
            / {
                'logs': Path('sessions') / 'sessions' / key,
                'sessions': Path('sessions') / key,
                'runtime': Path(key),
                'key': Path(key),
            }[link]
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(credential)

        match link:
            case 'logs':
                logs.rmdir()
                logs.symlink_to(external, target_is_directory=True)
            case 'sessions':
                (logs / 'sessions').symlink_to(external, target_is_directory=True)
            case 'runtime':
                (logs / 'sessions').mkdir()
                (logs / 'sessions' / 'sessions').symlink_to(
                    external, target_is_directory=True
                )
            case 'key':
                directory = logs / 'sessions' / 'sessions'
                directory.mkdir(parents=True)
                (directory / key).symlink_to(target)

        with accounted_trial(private_state) as recorder:
            discard_session_keys(logs, recorder)

        assert target.read_text() == credential
        remembered = peer in recorder.secrets()
        assert not remembered
        selected = {
            'logs': logs,
            'sessions': logs / 'sessions',
            'runtime': logs / 'sessions' / 'sessions',
            'key': logs / 'sessions' / 'sessions' / key,
        }[link]
        assert selected.is_symlink()
