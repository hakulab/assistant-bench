"""A trial-scoped inference proxy that keeps endpoint credentials on the host."""

import hmac
import re
import secrets
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx2
from aiohttp import web
from pydantic import TypeAdapter, ValidationError

from assistant_bench.generation import load_generation
from assistant_bench.harnesses.accounting import REQUEST_ID, TrialAccounting
from assistant_bench.harnesses.endpoint import (
    Endpoint,
    confirm_event_stream,
    is_event_stream,
    response_payload,
)
from assistant_bench.harnesses.usage import MessagesUsage, measure


type ProxyApi = Literal['anthropic-messages', 'openai-responses']

_REQUEST = TypeAdapter(dict[str, Any])
_EOL = re.compile(rb'[\r\n]')
_UTF8_BOM = b'\xef\xbb\xbf'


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

                if is_event_stream(upstream):
                    await _forward_event_stream(
                        request,
                        upstream,
                        response,
                        api=api,
                        recorder=recorder,
                        calls=calls,
                    )
                else:
                    await response.prepare(request)
                    await _forward_body(
                        upstream,
                        response,
                        api=api,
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
    recorder: TrialAccounting,
    calls: list[dict[str, Any]],
) -> None:
    first_frame = True
    usage = MessagesUsage()
    message: dict[str, Any] = {}
    async with confirm_event_stream(api, upstream, recorder=recorder) as tracker:
        await response.prepare(request)
        async for frame, terminated in _sse_frames(upstream.aiter_bytes()):
            if terminated:
                payload_frame = frame.removeprefix(_UTF8_BOM) if first_frame else frame
                first_frame = False
                data = _sse_data(payload_frame)
                if data and data != '[DONE]':
                    completed = _sse_terminal(
                        _REQUEST.validate_json(data), message, usage
                    )
                    if completed is not None:
                        await tracker.confirm(completed)
                        calls.append(_call_summary(api, completed))
            await response.write(frame)
        if tracker.admitted and not tracker.confirmed:
            raise ValueError('The inference stream has no terminal receipt.')


async def _forward_body(
    upstream: httpx2.Response,
    response: web.StreamResponse,
    *,
    api: ProxyApi,
    calls: list[dict[str, Any]],
) -> None:
    if isinstance(upstream.request.extensions.get(REQUEST_ID), str):
        calls.append(_call_summary(api, response_payload(upstream)))
    async for chunk in upstream.aiter_bytes():
        await response.write(chunk)


async def _sse_frames(
    chunks: AsyncIterator[bytes],
) -> AsyncIterator[tuple[bytes, bool]]:
    buffer = bytearray()
    frame = bytearray()
    async for chunk in chunks:
        buffer.extend(chunk)
        for completed in _drain_frames(buffer, frame, eof=False):
            yield completed, True
    for completed in _drain_frames(buffer, frame, eof=True):
        yield completed, True
    if frame or buffer:
        frame.extend(buffer)
        yield bytes(frame), False


def _drain_frames(buffer: bytearray, frame: bytearray, *, eof: bool) -> list[bytes]:
    completed: list[bytes] = []
    while match := _EOL.search(buffer):
        pos = match.start()
        if buffer[pos] == 0x0D:
            if pos + 1 == len(buffer):
                if not eof:
                    break
                end = pos + 1
            elif buffer[pos + 1] == 0x0A:
                end = pos + 2
            else:
                end = pos + 1
        else:
            end = pos + 1
        frame.extend(buffer[:end])
        del buffer[:end]
        if pos == 0:
            completed.append(bytes(frame))
            frame.clear()
    return completed


def _sse_data(frame: bytes) -> str | None:
    data: list[str] = []
    for raw_line in frame.splitlines():
        line = raw_line.decode('utf-8')
        if not line or line.startswith(':'):
            continue
        field_name, _, value = line.partition(':')
        if field_name == 'data':
            data.append(value.removeprefix(' '))
    return '\n'.join(data) if data else None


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
