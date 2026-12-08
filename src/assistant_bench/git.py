"""Git subprocess environment isolation."""

import os
import subprocess
from functools import cache


def git_environment() -> dict[str, str]:
    """Exclude Git's repository-local variables from the inherited environment."""
    variables = _local_env_vars()
    return {name: value for name, value in os.environ.items() if name not in variables}


@cache
def _local_env_vars() -> frozenset[str]:
    return frozenset(
        subprocess.check_output(
            ['git', 'rev-parse', '--local-env-vars'],
            stderr=subprocess.PIPE,
            text=True,
        ).splitlines()
    )
