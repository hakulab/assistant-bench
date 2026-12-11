"""System harness names, each mapped to the Harbor agent that runs it.

Harbor records each trial's agent and environment in the job's `config.json`,
where `harbor job resume` reads them back, so an import path never changes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from assistant_bench.catalog import Api, System, SystemIdentity
from assistant_bench.harnesses import options
from assistant_bench.harnesses.identity import (
    IGNORED_SPEC_PATHS,
    FingerprintMismatchError,
    GenerationSpec,
    pool_digest,
    prompt_digest,
    resolve_pool_digest,
    spec_diff,
)


if TYPE_CHECKING:
    from assistant_bench.harnesses.accounting import TrialAccounting


def _sanitize_claude_logs(logs: Path, recorder: TrialAccounting) -> None:
    from assistant_bench.harnesses.installed import discard_session_keys

    discard_session_keys(logs, recorder)


@dataclass(frozen=True)
class Harness:
    """A Harbor agent and how the bench configures it."""

    import_path: str
    options: Callable[[SystemIdentity], dict[str, Any]]
    """Builds the agent's kwargs other than the trial labels."""

    apis: tuple[Api, ...] = (
        'openai-chat-completions',
        'openai-responses',
        'anthropic-messages',
    )
    harbor_loop: bool = False
    installed: bool = False
    model_prefix: str = ''
    sanitize_logs: Callable[[Path, TrialAccounting], None] | None = None

    sends_prompt: bool = False
    single_call: bool = False
    """Makes one request without acting in the task's environment.

    A job using only these harnesses runs in `HOST_ENVIRONMENT` without a
    container. They cannot solve task-family tasks.
    """


HOST_ENVIRONMENT = 'assistant_bench.harnesses.host:HostEnvironment'
INSTALLED_DOCKER_ENVIRONMENT = 'assistant_bench.harnesses.docker:InstalledDocker'

HARNESSES: dict[str, Harness] = {
    'generate': Harness(
        import_path='assistant_bench.harnesses.generate:Generate',
        options=options.generate,
        sends_prompt=True,
        single_call=True,
    ),
    'terminus-2': Harness(
        import_path='assistant_bench.harnesses.terminus:Terminus',
        options=options.terminus,
        harbor_loop=True,
    ),
    'claude-code': Harness(
        import_path='assistant_bench.harnesses.installed:ClaudeCode',
        options=options.claude_code,
        apis=('anthropic-messages',),
        harbor_loop=True,
        installed=True,
        model_prefix='anthropic/',
        sanitize_logs=_sanitize_claude_logs,
    ),
    'codex': Harness(
        import_path='assistant_bench.harnesses.installed:Codex',
        options=options.codex,
        apis=('openai-responses',),
        harbor_loop=True,
        installed=True,
        model_prefix='openai/',
    ),
}


def harness_for_import_path(import_path: str | None) -> Harness | None:
    """Return the registered harness matching a Harbor agent `import_path`."""
    if import_path is None:
        return None
    for harness in HARNESSES.values():
        if harness.import_path == import_path:
            return harness
    return None


def generation_spec(identity: SystemIdentity) -> GenerationSpec:
    """Return the canonical behavior-shaping spec of `identity`.

    It covers the harness, canonical catalog model, generation version, and
    every agent kwarg except trial labels, replacing raw `system_prompt` text
    with its SHA-256 `prompt_digest`.
    """
    harness = HARNESSES[identity.harness]
    opts = dict(harness.options(identity))
    if 'system_prompt' in opts:
        opts['prompt_digest'] = prompt_digest(opts.pop('system_prompt'))
    return GenerationSpec(
        harness=identity.harness,
        model=identity.model,
        version=identity.generation.version(harness.harbor_loop, identity.api),
        options=opts,
    )


def fingerprint(identity: SystemIdentity) -> str:
    """Hash of what shapes the outputs. Votes pool by derived pool digest."""
    return pool_digest(generation_spec(identity))


def agent_kwargs(system: System) -> dict[str, Any]:
    """Return the harness's kwargs with the labels that collection reads."""
    spec = generation_spec(system)
    labels: dict[str, Any] = {
        'system': system.name,
        'fingerprint': pool_digest(spec),
        'spec': spec.model_dump(mode='json'),
    }
    return labels | HARNESSES[system.harness].options(system)


__all__ = [
    'HARNESSES',
    'HOST_ENVIRONMENT',
    'IGNORED_SPEC_PATHS',
    'INSTALLED_DOCKER_ENVIRONMENT',
    'FingerprintMismatchError',
    'GenerationSpec',
    'Harness',
    'agent_kwargs',
    'fingerprint',
    'generation_spec',
    'harness_for_import_path',
    'pool_digest',
    'prompt_digest',
    'resolve_pool_digest',
    'spec_diff',
]
