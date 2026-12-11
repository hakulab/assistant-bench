import asyncio

import httpx
import httpx2
import pytest


class TestNetworkGuard:
    @pytest.mark.parametrize(
        'client_type',
        [httpx.AsyncClient, httpx2.AsyncClient],
        ids=['httpx', 'httpx2'],
    )
    def test_blocks_non_loopback_requests_before_network_io(
        self, client_type: type[httpx.AsyncClient] | type[httpx2.AsyncClient]
    ) -> None:
        async def request() -> None:
            async with client_type() as client:
                await client.get('https://example.com/v1/responses')

        with pytest.raises(pytest.fail.Exception, match='non-loopback.*example.com'):
            asyncio.run(request())

    @pytest.mark.parametrize(
        'client_type',
        [httpx.Client, httpx2.Client],
        ids=['httpx', 'httpx2'],
    )
    @pytest.mark.parametrize(
        ('method', 'url'),
        [
            ('POST', 'https://example.com/release'),
            ('GET', 'https://example.com/unregistered'),
            ('GET', 'http://example.com/release'),
        ],
    )
    def test_registered_downloads_never_permit_model_posts_or_other_paths(
        self,
        loopback_requests_only: set[tuple[str, str]],
        client_type: type[httpx.Client] | type[httpx2.Client],
        method: str,
        url: str,
    ) -> None:
        loopback_requests_only.add(('example.com', '/release'))

        with (
            client_type() as client,
            pytest.raises(pytest.fail.Exception, match='non-loopback'),
        ):
            client.request(method, url)

    @pytest.mark.parametrize(
        'client_type',
        [httpx.AsyncClient, httpx2.AsyncClient],
        ids=['httpx', 'httpx2'],
    )
    def test_registered_downloads_never_permit_async_model_transport(
        self,
        loopback_requests_only: set[tuple[str, str]],
        client_type: type[httpx.AsyncClient] | type[httpx2.AsyncClient],
    ) -> None:
        loopback_requests_only.add(('example.com', '/release'))

        async def request() -> None:
            async with client_type() as client:
                with pytest.raises(pytest.fail.Exception, match='non-loopback'):
                    await client.get('https://example.com/release')

        asyncio.run(request())
