"""Verified, versioned Linux CLI artifacts uploaded into task containers."""

import hashlib
import io
import os
import re
import tarfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import httpx2
from filelock import FileLock

from assistant_bench.messages import InputError, code
from assistant_bench.paths import data_dir, write_atomically


CLAUDE_RELEASES = 'https://downloads.claude.ai/claude-code-releases'
CODEX_RELEASES = 'https://api.github.com/repos/openai/codex/releases/tags'
PLATFORMS = {'aarch64': 'arm64', 'x86_64': 'x64'}

type Downloader = Callable[[httpx2.Client, str, str, str], bytes]


@dataclass(frozen=True)
class Installer:
    """How a pinned vendor CLI is fetched, verified, and named on disk."""

    command: str
    download: Downloader


def artifact(harness: str, version: str, architecture: str) -> Path:
    installer = INSTALLERS.get(harness)
    if installer is None:
        raise InputError(
            f'Unknown installed harness `{harness}`. Choose among {code(INSTALLERS)}.'
        )
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise InputError(
            'An installed agent needs a pinned `major.minor.patch` version.'
        )
    if architecture not in PLATFORMS:
        raise InputError(
            f'Installed agents do not support architecture `{architecture}`.'
        )
    platform = f'linux-{PLATFORMS[architecture]}'
    path = data_dir() / 'agents' / harness / version / platform / installer.command
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path.with_suffix('.lock'))):
        if not path.is_file():
            _download(installer, version, architecture, platform, path)
    return path


def _download(
    installer: Installer,
    version: str,
    architecture: str,
    platform: str,
    path: Path,
) -> None:
    with httpx2.Client(follow_redirects=True, timeout=120) as client:
        content = installer.download(client, version, architecture, platform)

    write_atomically(path, content, mode=0o755)


# --------------------------------------------------------------------------------------
# Installers
# --------------------------------------------------------------------------------------


def _download_claude_code(
    client: httpx2.Client, version: str, _architecture: str, platform: str
) -> bytes:
    manifest = client.get(f'{CLAUDE_RELEASES}/{version}/manifest.json')
    manifest.raise_for_status()
    checksum = manifest.json()['platforms'][platform]['checksum']
    response = client.get(f'{CLAUDE_RELEASES}/{version}/{platform}/claude')
    response.raise_for_status()
    content = response.content
    _verify(content, checksum)
    return content


def _download_codex(
    client: httpx2.Client, version: str, architecture: str, _platform: str
) -> bytes:
    target = f'codex-{architecture}-unknown-linux-musl'
    name = f'{target}.tar.gz'
    token = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN')
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    release = client.get(
        f'{CODEX_RELEASES}/rust-v{version}',
        headers=headers,
        follow_redirects=False,
    )
    release.raise_for_status()
    asset = next(asset for asset in release.json()['assets'] if asset['name'] == name)
    response = client.get(asset['browser_download_url'])
    response.raise_for_status()
    _verify(response.content, asset['digest'].removeprefix('sha256:'))
    with tarfile.open(fileobj=io.BytesIO(response.content), mode='r:gz') as archive:
        member = archive.extractfile(target)
        if member is None:
            raise InputError('The Codex release archive contains no executable.')
        with member:
            return member.read()


def _verify(content: bytes, expected: str) -> None:
    if hashlib.sha256(content).hexdigest() != expected:
        raise InputError(
            'The installed agent download differs from its published checksum.'
        )


INSTALLERS: Mapping[str, Installer] = {
    'claude-code': Installer(command='claude', download=_download_claude_code),
    'codex': Installer(command='codex', download=_download_codex),
}
