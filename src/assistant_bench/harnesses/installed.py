"""Pinned vendor CLIs with host-only endpoint credentials and trial labels."""

import asyncio
import hashlib
import re
import shlex
from abc import ABC, abstractmethod
from collections.abc import Mapping
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, override

from harbor.agents.agent_auth_resolution import ResolvedModelConnection
from harbor.agents.installed.base import BaseInstalledAgent
from harbor.agents.installed.claude_code import (
    ClaudeCode as HarborClaudeCode,
    ClaudeCodeOptions as HarborClaudeCodeOptions,
)
from harbor.agents.installed.codex import (
    Codex as HarborCodex,
    CodexOptions as HarborCodexOptions,
)
from harbor.agents.options import Env
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from assistant_bench.catalog import Api
from assistant_bench.harnesses import cache, proxy
from assistant_bench.harnesses.accounting import TrialAccounting, current_trial
from assistant_bench.harnesses.docker import check_local_context
from assistant_bench.harnesses.endpoint import Endpoint, preflight
from assistant_bench.harnesses.options import Labels
from assistant_bench.harnesses.usage import record_calls


# --------------------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------------------


class PinnedVersion(BaseModel):
    version: str | None = Field(pattern=r'^\d+\.\d+\.\d+$')

    @field_validator('version')
    @classmethod
    def _require_version(cls, value: str | None) -> str:
        if value is None:
            raise ValueError('A pinned CLI version is required')
        return value


class ClaudeCodeOptions(PinnedVersion, HarborClaudeCodeOptions, Labels):
    max_output_tokens: Annotated[int, Env('CLAUDE_CODE_MAX_OUTPUT_TOKENS')] = Field(
        gt=0
    )


class CodexOptions(PinnedVersion, HarborCodexOptions, Labels):
    pass


class _SessionKey(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    peer_token: str = Field(alias='peerToken', pattern=r'^[0-9a-f]{32}$')
    proc_start: str = Field(default='', alias='procStart')
    proc_start_ft: str = Field(default='', alias='procStartFt')
    pid_domain: str = Field(default='', alias='pidDomain')


# --------------------------------------------------------------------------------------
# Agents
# --------------------------------------------------------------------------------------


class _InstalledAgent(ABC):
    harness_name: ClassVar[str]
    api: ClassVar[Api]
    model_prefix: ClassVar[str]
    binary_sha256: str | None = None

    if TYPE_CHECKING:

        def _get_env(self, key: str, *alternatives: str) -> str | None: ...

    @classmethod
    def check_model_credentials(
        cls,
        connection: ResolvedModelConnection,
        *,
        kwargs: dict[str, Any],
        env: Mapping[str, str],
        explicit_env: Mapping[str, str] | None = None,
    ) -> None:
        preflight(env, cls.api)

    async def install(self, environment: BaseEnvironment) -> None:
        assert isinstance(self, BaseInstalledAgent)
        assert isinstance(self.options, PinnedVersion)
        version = self.options.version
        assert version is not None
        await check_local_context()
        result = await environment.exec(command='uname -m')
        if result.return_code or result.stdout is None:
            raise RuntimeError('Could not determine the task container architecture.')
        path = await asyncio.to_thread(
            cache.artifact, self.harness_name, version, result.stdout.strip()
        )
        command = cache.INSTALLERS[self.harness_name].command
        destination = f'/usr/local/bin/{command}'
        await environment.upload_file(path, destination)
        result = await environment.exec(
            command=f'chmod 755 {shlex.quote(destination)} && {command} --version',
            user='root',
        )
        if result.return_code or version not in (result.stdout or '').split():
            raise RuntimeError(
                f'The installed `{command}` does not report version `{version}`.'
            )
        self.binary_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        assert isinstance(self, BaseInstalledAgent)
        endpoint = Endpoint.read(self._get_env, self.api)
        model = (
            self.model_name.removeprefix(self.model_prefix) if self.model_name else ''
        )
        calls: list[dict[str, Any]] = []
        failed = True
        with current_trial().track() as recorder:
            try:
                async with proxy.connect(
                    endpoint, self.api, model, recorder=recorder
                ) as connection:
                    calls = connection.calls
                    self._configure_connection(connection)
                    await self._run_agent(instruction, environment, context)
                failed = False
            finally:
                await self._finish(environment, context, calls, failed=failed)

    @abstractmethod
    def _configure_connection(self, connection: proxy.Connection) -> None: ...

    @abstractmethod
    async def _run_agent(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None: ...

    async def _finish(
        self,
        environment: BaseEnvironment,
        context: AgentContext,
        calls: list[dict[str, Any]],
        *,
        failed: bool,
    ) -> None:
        assert isinstance(self, BaseInstalledAgent)
        try:
            await environment.download_dir(
                self.environment_logs_dir.as_posix(), self.logs_dir
            )
            self.populate_context_post_run(context)
        except Exception:
            if not failed:
                raise
            self.logger.warning(
                'Native agent logs could not be synchronized after a failed run.'
            )
        finally:
            self._record(context, calls)

    def _record(self, context: AgentContext, calls: list[dict[str, Any]]) -> None:
        context.metadata = {
            **(context.metadata or {}),
            'binary_sha256': self.binary_sha256,
            'harbor_version': metadata.version('harbor'),
        }
        record_calls(context, calls)


class ClaudeCode(_InstalledAgent, HarborClaudeCode):
    options_model: ClassVar[type[HarborClaudeCodeOptions]] = ClaudeCodeOptions
    harness_name: ClassVar[str] = 'claude-code'
    api: ClassVar[Api] = 'anthropic-messages'
    model_prefix: ClassVar[str] = 'anthropic/'

    @override
    def _resolve_auth_env(self) -> dict[str, str]:
        return {
            'ANTHROPIC_BASE_URL': self._extra_env['ANTHROPIC_BASE_URL'],
            'ANTHROPIC_AUTH_TOKEN': self._extra_env['ANTHROPIC_AUTH_TOKEN'],
        }

    @override
    def _configure_connection(self, connection: proxy.Connection) -> None:
        self._base_url = connection.url
        self._extra_env.update(
            {
                'ANTHROPIC_BASE_URL': connection.url,
                'ANTHROPIC_AUTH_TOKEN': connection.token,
            }
        )

    @override
    async def _run_agent(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        await HarborClaudeCode.run(self, instruction, environment, context)


class Codex(_InstalledAgent, HarborCodex):
    options_model: ClassVar[type[HarborCodexOptions]] = CodexOptions
    harness_name: ClassVar[str] = 'codex'
    api: ClassVar[Api] = 'openai-responses'
    model_prefix: ClassVar[str] = 'openai/'

    @override
    def _resolve_auth_json_path(self) -> Path | None:
        return None

    @override
    def _configure_connection(self, connection: proxy.Connection) -> None:
        self._base_url = f'{connection.url}/v1'
        self._extra_env.update(
            {
                'OPENAI_BASE_URL': self._base_url,
                'OPENAI_API_KEY': connection.token,
            }
        )

    @override
    async def _run_agent(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        await HarborCodex.run(self, instruction, environment, context)


def discard_session_keys(logs: Path, recorder: TrialAccounting) -> None:
    """Remove Claude's validated messaging credentials from downloaded logs."""
    sessions = logs / 'sessions'
    directory = sessions / 'sessions'
    for parent in (logs, sessions, directory):
        if parent.is_symlink() or not parent.is_dir():
            return
    for path in directory.iterdir():
        if (
            re.fullmatch(r'[0-9]+\.[0-9a-f]{64}\.key(?:\.tmp\.[0-9a-f]+)?', path.name)
            is None
            or path.is_symlink()
            or not path.is_file()
        ):
            continue
        try:
            key = _SessionKey.model_validate_json(path.read_bytes())
        except ValidationError:
            continue
        recorder.remember_secret(key.peer_token)
        path.unlink()
