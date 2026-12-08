"""A trial-scoped inference proxy that keeps endpoint credentials on the host."""

import hmac
import secrets
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx2
from aiohttp import web
from anthropic._streaming import SSEDecoder
from pydantic import TypeAdapter, ValidationError

from assistant_bench.generation import load_generation
from assistant_bench.harnesses.accounting import REQUEST_ID, TrialAccounting
from assistant_bench.harnesses.endpoint import (
    Endpoint,
    is_event_stream,
    receipt,
    request_id,
)
from assistant_bench.harnesses.usage import MessagesUsage, measure


type ProxyApi = Literal['anthropic-messages', 'openai-responses']

_REQUEST = TypeAdapter(dict[str, Any])


# ── Proxy ──


@dataclass(frozen=True)
class Connection:
    url: str
    token: str
    calls: list[dict[str, Any]] = field(default_factory=list)


@asynccontextmanager
async def connect(
    endpoint: Endpoint, api: ProxyApi, model: str, *, recorder: TrialAccounting
) -> AsyncGenerator[Connection]:
    """Expose only the selected model's inference paths until the trial finishes."""
    token = secrets.token_urlsafe(32)
    recorder.remember_secret(token)
    api_key = endpoint.api_key()
    calls: list[dict[str, Any]] = []
    paths = (
        ('/v1/messages', '/v1/messages/count_tokens')
        if api == 'anthropic-messages'
        else ('/v1/responses',)
    )
    async with endpoint.http_client(api, recorder=recorder) as client:

        async def forward(request: web.Request) -> web.StreamResponse:
            body = await _validate_request(request, api, token, model)
            url, headers = _upstream_request(
                request, endpoint, api, api_key, client.configured_headers
            )
            async with client.stream(
                'POST',
                url,
                params=request.query,
                content=body,
                headers=headers,
            ) as upstream:
                response_headers = (
                    {'Content-Type': content_type}
                    if (content_type := upstream.headers.get('content-type'))
                    is not None
                    else None
                )
                response = web.StreamResponse(
                    status=upstream.status_code,
                    headers=response_headers,
                )

                admission_id = upstream.request.extensions.get(REQUEST_ID)
                admitted = admission_id if isinstance(admission_id, str) else None
                if is_event_stream(upstream):
                    await _forward_event_stream(
                        request,
                        upstream,
                        response,
                        api=api,
                        admission_id=admitted,
                        recorder=recorder,
                        calls=calls,
                    )
                else:
                    await response.prepare(request)
                    await _forward_body(
                        upstream,
                        response,
                        api=api,
                        admission_id=admitted,
                        calls=calls,
                    )
                await response.write_eof()
                return response

        app = web.Application(client_max_size=0)
        for path in paths:
            app.router.add_post(path, forward)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
        await runner.setup()
        try:
            # Docker containers reach the host proxy through its network interface.
            await web.TCPSite(runner, '0.0.0.0', 0).start()  # noqa: S104
            port = runner.addresses[0][1]
            yield Connection(f'http://host.docker.internal:{port}', token, calls)
        finally:
            await runner.cleanup()


# ── Forwarding ──


class _FrameDecoder(SSEDecoder):
    def frames(self, chunks: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
        return self._aiter_chunks(chunks)


async def _validate_request(
    request: web.Request, api: ProxyApi, token: str, model: str
) -> bytes:
    provided = request.headers.get('x-api-key', '')
    authorization = request.headers.get('Authorization', '')
    if authorization.startswith('Bearer '):
        provided = authorization.removeprefix('Bearer ')
    if not hmac.compare_digest(provided, token):
        raise web.HTTPUnauthorized()
    queries = ('', 'beta=true') if api == 'anthropic-messages' else ('',)
    if request.query_string not in queries:
        raise web.HTTPBadRequest()

    body = await request.read()
    try:
        payload = _REQUEST.validate_json(body)
    except ValidationError:
        raise web.HTTPBadRequest() from None
    if payload.get('model') != model:
        raise web.HTTPForbidden()
    return body


def _upstream_request(
    request: web.Request,
    endpoint: Endpoint,
    api: ProxyApi,
    api_key: str,
    configured_headers: Mapping[str, str],
) -> tuple[str, dict[str, str]]:
    path = (
        request.path
        if api == 'anthropic-messages'
        else request.path.removeprefix('/v1')
    )
    headers = {
        **configured_headers,
        'authorization': f'Bearer {api_key}',
        'content-type': 'application/json',
    }
    if api == 'anthropic-messages':
        headers['anthropic-version'] = load_generation().anthropic_api_version
        if beta := request.headers.get('anthropic-beta'):
            headers['anthropic-beta'] = beta
    return f'{str(endpoint.base_url).rstrip("/")}{path}', headers


async def _forward_event_stream(
    request: web.Request,
    upstream: httpx2.Response,
    response: web.StreamResponse,
    *,
    api: ProxyApi,
    admission_id: str | None,
    recorder: TrialAccounting,
    calls: list[dict[str, Any]],
) -> None:
    terminal = False
    usage = MessagesUsage()
    message: dict[str, Any] = {}
    decoder = _FrameDecoder()
    try:
        await response.prepare(request)
        async for frame in decoder.frames(upstream.aiter_bytes()):
            for event in decoder.iter_bytes(iter([frame])):
                if not event.data or event.data == '[DONE]':
                    continue
                completed = _sse_terminal(
                    _REQUEST.validate_python(event.json()), message, usage
                )
                if completed is not None:
                    assert admission_id is not None
                    await recorder.confirm(
                        admission_id,
                        receipt(
                            api,
                            completed,
                            upstream.status_code,
                            request_id(api, upstream.headers),
                        ),
                    )
                    terminal = True
                    calls.append(_call_summary(api, completed))
            await response.write(frame)
        if admission_id is not None and not terminal:
            raise ValueError('The inference stream has no terminal receipt.')
    except BaseException:
        if admission_id is not None and not terminal:
            await recorder.uncertain()
        raise


async def _forward_body(
    upstream: httpx2.Response,
    response: web.StreamResponse,
    *,
    api: ProxyApi,
    admission_id: str | None,
    calls: list[dict[str, Any]],
) -> None:
    if admission_id is not None:
        try:
            payload = _REQUEST.validate_json(upstream.content)
        except ValidationError:
            payload = {}
        calls.append(_call_summary(api, payload))
    async for chunk in upstream.aiter_bytes():
        await response.write(chunk)


def _sse_terminal(
    data: Mapping[str, Any], message: dict[str, Any], usage: MessagesUsage
) -> dict[str, Any] | None:
    kind = data.get('type')
    if kind == 'message_start':
        message.clear()
        message.update(_REQUEST.validate_python(data['message']))
        usage.start(message.get('usage'))
        return None
    if kind == 'message_delta':
        usage.delta(data.get('usage'))
        message.update(data.get('delta') or {})
        return None
    if kind == 'message_stop':
        return {**message, 'usage': usage.final_payload}
    if kind in ('response.completed', 'response.incomplete', 'response.failed'):
        return _REQUEST.validate_python(data['response'])
    return None


def _call_summary(api: ProxyApi, payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        **measure(api, payload.get('usage')),
        'responded': True,
        'response_model': payload.get('model'),
    }
