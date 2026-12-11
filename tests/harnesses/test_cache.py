import hashlib
import io
import tarfile
from pathlib import Path
from typing import Any

import httpx2
import pytest

from assistant_bench.harnesses import cache
from assistant_bench.messages import InputError


class TestArtifact:
    @pytest.mark.parametrize('harness', ['claude-code', 'codex'])
    @pytest.mark.parametrize(
        'valid', [True, False], ids=['verified', 'checksum-mismatch']
    )
    def test_caches_only_an_artifact_matching_the_vendor_checksum(
        self,
        data_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        harness: str,
        valid: bool,
    ) -> None:
        monkeypatch.delenv('GH_TOKEN', raising=False)
        monkeypatch.delenv('GITHUB_TOKEN', raising=False)
        content = b'example CLI binary'
        archive_buffer = io.BytesIO()
        with tarfile.open(fileobj=archive_buffer, mode='w:gz') as archive:
            member = tarfile.TarInfo('codex-aarch64-unknown-linux-musl')
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
        downloaded = content if harness == 'claude-code' else archive_buffer.getvalue()
        digest = hashlib.sha256(downloaded).hexdigest() if valid else '0' * 64
        requests: list[str] = []

        def handle(request: httpx2.Request) -> httpx2.Response:
            assert 'authorization' not in request.headers
            requests.append(request.url.path)
            if request.url.path.endswith('manifest.json'):
                return httpx2.Response(
                    200, json={'platforms': {'linux-arm64': {'checksum': digest}}}
                )
            if request.url.path.endswith('rust-v1.2.3'):
                return httpx2.Response(
                    200,
                    json={
                        'assets': [
                            {
                                'name': 'codex-aarch64-unknown-linux-musl.tar.gz',
                                'digest': f'sha256:{digest}',
                                'browser_download_url': 'https://example.com/codex.tar.gz',
                            }
                        ]
                    },
                )
            return httpx2.Response(200, content=downloaded)

        client = httpx2.Client

        def build(**kwargs: Any) -> httpx2.Client:
            return client(**kwargs, transport=httpx2.MockTransport(handle))

        monkeypatch.setattr(httpx2, 'Client', build)

        if valid:
            path = cache.artifact(harness, '1.2.3', 'aarch64')
            first_requests = requests.copy()
            reused = cache.artifact(harness, '1.2.3', 'aarch64')

            assert path.read_bytes() == content
            assert path.stat().st_mode & 0o111
            assert reused == path
            assert requests == first_requests
        else:
            with pytest.raises(InputError, match='published checksum'):
                cache.artifact(harness, '1.2.3', 'aarch64')

            assert not [
                path
                for path in (data_dir / 'agents').rglob('*')
                if path.is_file() and path.name in ('claude', 'codex')
            ]

    @pytest.mark.parametrize(
        ('token', 'fallback', 'redirected'),
        [
            ('primary-token', 'fallback-token', False),
            (None, 'fallback-token', False),
            ('', 'fallback-token', False),
            ('primary-token', 'fallback-token', True),
        ],
        ids=['gh-token', 'github-token', 'empty-gh-token', 'metadata-redirect'],
    )
    def test_authenticates_only_the_release_metadata_without_following_redirects(
        self,
        monkeypatch: pytest.MonkeyPatch,
        token: str | None,
        fallback: str,
        redirected: bool,
    ) -> None:
        if token is None:
            monkeypatch.delenv('GH_TOKEN', raising=False)
        else:
            monkeypatch.setenv('GH_TOKEN', token)
        monkeypatch.setenv('GITHUB_TOKEN', fallback)
        content = b'example CLI binary'
        archive_buffer = io.BytesIO()
        with tarfile.open(fileobj=archive_buffer, mode='w:gz') as archive:
            member = tarfile.TarInfo('codex-aarch64-unknown-linux-musl')
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
        downloaded = archive_buffer.getvalue()
        digest = hashlib.sha256(downloaded).hexdigest()
        requests: list[str] = []

        def handle(request: httpx2.Request) -> httpx2.Response:
            requests.append(str(request.url))
            if request.url.path.endswith('rust-v1.2.3'):
                assert request.headers['authorization'] == f'Bearer {token or fallback}'
                if redirected:
                    return httpx2.Response(
                        302, headers={'location': 'https://api.github.com/redirected'}
                    )
                return httpx2.Response(
                    200,
                    json={
                        'assets': [
                            {
                                'name': 'codex-aarch64-unknown-linux-musl.tar.gz',
                                'digest': f'sha256:{digest}',
                                'browser_download_url': 'https://example.com/codex.tar.gz',
                            }
                        ]
                    },
                )
            assert 'authorization' not in request.headers
            if request.url.host == 'example.com':
                return httpx2.Response(
                    302, headers={'location': 'https://assets.example.com/codex.tar.gz'}
                )
            assert request.url.host == 'assets.example.com'
            return httpx2.Response(200, content=downloaded)

        client = httpx2.Client

        def build(**kwargs: Any) -> httpx2.Client:
            return client(**kwargs, transport=httpx2.MockTransport(handle))

        monkeypatch.setattr(httpx2, 'Client', build)

        if redirected:
            with pytest.raises(httpx2.HTTPStatusError):
                cache.artifact('codex', '1.2.3', 'aarch64')

            assert requests == [f'{cache.CODEX_RELEASES}/rust-v1.2.3']
        else:
            path = cache.artifact('codex', '1.2.3', 'aarch64')

            assert path.read_bytes() == content
            assert requests == [
                f'{cache.CODEX_RELEASES}/rust-v1.2.3',
                'https://example.com/codex.tar.gz',
                'https://assets.example.com/codex.tar.gz',
            ]

    def test_dispatches_registered_installer_and_rejects_unknown_harness(
        self,
        data_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[tuple[str, str, str]] = []
        payload = b'#!/bin/sh\necho 1.2.3\n'

        def download(
            _client: httpx2.Client, version: str, architecture: str, platform: str
        ) -> bytes:
            calls.append((version, architecture, platform))
            return payload

        monkeypatch.setattr(
            cache,
            'INSTALLERS',
            {
                **cache.INSTALLERS,
                'custom-cli': cache.Installer(command='custom', download=download),
            },
        )

        path = cache.artifact('custom-cli', '1.2.3', 'x86_64')
        reused = cache.artifact('custom-cli', '1.2.3', 'x86_64')

        assert path == (
            data_dir / 'agents' / 'custom-cli' / '1.2.3' / 'linux-x64' / 'custom'
        )
        assert reused == path
        assert path.read_bytes() == payload
        assert path.stat().st_mode & 0o111
        assert calls == [('1.2.3', 'x86_64', 'linux-x64')]

        with pytest.raises(
            InputError,
            match=(
                r'Unknown installed harness `unknown-cli`\. '
                r'Choose among `claude-code`, `codex`, `custom-cli`\.'
            ),
        ):
            cache.artifact('unknown-cli', '1.2.3', 'x86_64')
