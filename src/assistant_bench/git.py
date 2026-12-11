"""Shared Git subprocess helpers and environment isolation."""

import os
import re
import subprocess
from collections.abc import Sequence
from functools import cache
from pathlib import Path


COMMIT_SHA_PATTERN = r'^[0-9a-f]{40}$'
_COMMIT_SHA_RE = re.compile(COMMIT_SHA_PATTERN)


def is_commit_sha(value: str) -> bool:
    """Return whether `value` is a full 40-character lowercase hex Git SHA."""
    return _COMMIT_SHA_RE.fullmatch(value) is not None


def git_environment() -> dict[str, str]:
    """Exclude Git's repository-local variables from the inherited environment."""
    variables = _local_env_vars()
    return {name: value for name, value in os.environ.items() if name not in variables}


def run_git(
    root: Path,
    arguments: Sequence[str],
    *,
    content: bytes | None = None,
    check: bool = True,
    capture_stderr: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    """Run `git -C <root>` with repository-local environment variables removed."""
    return subprocess.run(
        ['git', '-C', str(root), *arguments],
        input=content,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE if capture_stderr else None,
        env=git_environment(),
        check=check,
    )


def is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    """Return whether `ancestor` is an ancestor of `descendant` in `root`."""
    return (
        run_git(
            root,
            ['merge-base', '--is-ancestor', ancestor, descendant],
            check=False,
        ).returncode
        == 0
    )


def parse_nul_bytes(output: bytes) -> list[str]:
    """Decode NUL-delimited `-z` Git output into non-empty filesystem strings."""
    return [os.fsdecode(entry) for entry in output.split(b'\0') if entry]


@cache
def _local_env_vars() -> frozenset[str]:
    return frozenset(
        subprocess.check_output(
            ['git', 'rev-parse', '--local-env-vars'],
            stderr=subprocess.PIPE,
            text=True,
        ).splitlines()
    )
