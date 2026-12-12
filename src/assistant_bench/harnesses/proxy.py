"""A trial-scoped inference proxy that keeps endpoint credentials on the host."""

import hmac
import secrets
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx2
from aiohttp import web
from pydantic import TypeAdapter, ValidationError

from assistant_bench.catalog import Api
from assistant_bench.generation import load_generation
from assistant_bench.harnesses.accounting import TrialAccounting
from assistant_bench.harnesses.endpoint import (
    ConfirmedResponse,
    Endpoint,
    confirm_event_stream,
    confirmed_response,
    is_event_stream,
)
from assistant_bench.harnesses.usage import MessagesUsage, usage_details


_REQUEST = TypeAdapter(dict[str, Any])
_CHOICES = TypeAdapter(list[dict[str, Any]])
_UTF8_BOM = b'\xef\xbb\xbf'


# --------------------------------------------------------------------------------------
# Proxy
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Connection:
    url: str
    token: str
    calls: list[dict[str, Any]] = field(default_factory=list)


@asynccontextmanager
async def connect(
    endpoint: Endpoint, api: Api, model: str, *, recorder: TrialAccounting
) -> AsyncGenerator[Connection]:
    """Expose only the selected model's inference paths until the trial finishes."""
    spec = _APIS[api]
    token = secrets.token_urlsafe(32)
    recorder.remember_secret(token)
    api_key = endpoint.api_key()
    calls: list[dict[str, Any]] = []
    async with endpoint.http_client(api, recorder=recorder) as client:

        async def forward(request: web.Request) -> web.StreamResponse:
            body = await _validate_request(request, spec, token, model)
            url, headers = _upstream_request(
                request, endpoint, spec, api_key, client.configured_headers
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
                        calls=calls,
                    )
                await response.write_eof()
                return response

        app = web.Application(client_max_size=0)
        for path in spec.routes:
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


# --------------------------------------------------------------------------------------
# Forwarding
# --------------------------------------------------------------------------------------


async def _validate_request(
    request: web.Request, spec: _ApiSpec, token: str, model: str
) -> bytes:
    provided = request.headers.get('x-api-key', '')
    authorization = request.headers.get('Authorization', '')
    if authorization.startswith('Bearer '):
        provided = authorization.removeprefix('Bearer ')
    if not hmac.compare_digest(provided, token):
        raise web.HTTPUnauthorized()
    if request.query_string not in spec.queries:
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
    spec: _ApiSpec,
    api_key: str,
    configured_headers: Mapping[str, str],
) -> tuple[str, dict[str, str]]:
    path = spec.routes[request.path]
    headers = {
        **configured_headers,
        'authorization': f'Bearer {api_key}',
        'content-type': 'application/json',
        **spec.extra_headers(request),
    }
    return f'{str(endpoint.base_url).rstrip("/")}{path}', headers


async def _forward_event_stream(
    request: web.Request,
    upstream: httpx2.Response,
    response: web.StreamResponse,
    *,
    api: Api,
    recorder: TrialAccounting,
    calls: list[dict[str, Any]],
) -> None:
    first_frame = True
    parser = _APIS[api].stream_parser()
    async with confirm_event_stream(api, upstream, recorder=recorder) as tracker:
        await response.prepare(request)
        async for frame, terminated in _sse_frames(upstream.aiter_bytes()):
            if terminated:
                payload_frame = frame.removeprefix(_UTF8_BOM) if first_frame else frame
                first_frame = False
                data = _sse_data(payload_frame)
                if data:
                    completed = parser.feed(data)
                    if completed is not None:
                        confirmed = await tracker.confirm(completed)
                        if confirmed is not None:
                            calls.append(_call_summary(confirmed))
            await response.write(frame)
        if tracker.admitted and not tracker.confirmed:
            raise ValueError('The inference stream has no terminal receipt.')


async def _forward_body(
    upstream: httpx2.Response,
    response: web.StreamResponse,
    *,
    calls: list[dict[str, Any]],
) -> None:
    if (confirmed := confirmed_response(upstream)) is not None:
        calls.append(_call_summary(confirmed))
    async for chunk in upstream.aiter_bytes():
        await response.write(chunk)


async def _sse_frames(
    chunks: AsyncIterator[bytes],
) -> AsyncIterator[tuple[bytes, bool]]:
    frame = bytearray()
    line_has_data = False
    pending_cr = False

    async for chunk in chunks:
        if not chunk:
            continue
        if pending_cr:
            chunk = b'\r' + chunk
        pending_cr = chunk.endswith(b'\r')
        if pending_cr:
            chunk = chunk[:-1]

        for line in chunk.splitlines(keepends=True):
            frame.extend(line)
            if line in (b'\r', b'\n', b'\r\n') and not line_has_data:
                yield bytes(frame), True
                frame.clear()
            line_has_data = not line.endswith((b'\r', b'\n'))

    if pending_cr:
        frame.extend(b'\r')
        if not line_has_data:
            yield bytes(frame), True
            return
    if frame:
        yield bytes(frame), False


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


def _call_summary(response: ConfirmedResponse) -> dict[str, Any]:
    return {
        **usage_details(response.receipt.usage, reported=response.usage_reported),
        'responded': True,
        'response_model': response.receipt.response_model,
    }


# --------------------------------------------------------------------------------------
# API Dispatch
# --------------------------------------------------------------------------------------


class _StreamParser(Protocol):
    def feed(self, data: str) -> dict[str, Any] | None: ...


class _MessagesStream:
    def __init__(self) -> None:
        self._message: dict[str, Any] = {}
        self._usage = MessagesUsage()

    def feed(self, data: str) -> dict[str, Any] | None:
        if data == '[DONE]':
            return None
        event = _REQUEST.validate_json(data)
        kind = event.get('type')
        if kind == 'message_start':
            self._message.clear()
            self._message.update(_REQUEST.validate_python(event['message']))
            self._usage.start(self._message.get('usage'))
            return None
        if kind == 'message_delta':
            self._usage.delta(event.get('usage'))
            self._message.update(event.get('delta') or {})
            return None
        if kind == 'message_stop':
            return {**self._message, 'usage': self._usage.final_payload}
        return None


class _ResponsesStream:
    def feed(self, data: str) -> dict[str, Any] | None:
        if data == '[DONE]':
            return None
        event = _REQUEST.validate_json(data)
        if event.get('type') in (
            'response.completed',
            'response.incomplete',
            'response.failed',
        ):
            return _REQUEST.validate_python(event['response'])
        return None


class _ChatCompletionsStream:
    def __init__(self) -> None:
        self._id: str | None = None
        self._model: str | None = None
        self._error: Any = None
        self._usage: Any = None
        self._choices: dict[int, dict[str, Any]] = {}
        self._finished = False

    def feed(self, data: str) -> dict[str, Any] | None:
        if self._finished:
            return None
        if data == '[DONE]':
            self._finished = True
            return self._payload()
        chunk = _REQUEST.validate_json(data)
        if isinstance(chunk.get('id'), str):
            self._id = chunk['id']
        if isinstance(chunk.get('model'), str):
            self._model = chunk['model']
        if chunk.get('error') is not None:
            self._error = chunk['error']
        if chunk.get('usage') is not None:
            self._usage = chunk['usage']
        try:
            choices = _CHOICES.validate_python(chunk.get('choices'))
        except ValidationError:
            choices = []
        for position, choice in enumerate(choices):
            index = choice.get('index')
            slot = (
                index
                if isinstance(index, int) and not isinstance(index, bool)
                else position
            )
            current = self._choices.setdefault(slot, {'index': slot})
            if (finish_reason := choice.get('finish_reason')) is not None:
                current['finish_reason'] = finish_reason
        if self._error is not None:
            self._finished = True
            return self._payload()
        return None

    def _payload(self) -> dict[str, Any]:
        return {
            'id': self._id,
            'model': self._model,
            'error': self._error,
            'choices': [self._choices[index] for index in sorted(self._choices)],
            'usage': self._usage,
        }


def _no_extra_headers(request: web.Request) -> dict[str, str]:
    return {}


def _anthropic_headers(request: web.Request) -> dict[str, str]:
    headers = {'anthropic-version': load_generation().anthropic_api_version}
    if beta := request.headers.get('anthropic-beta'):
        headers['anthropic-beta'] = beta
    return headers


@dataclass(frozen=True)
class _ApiSpec:
    routes: Mapping[str, str]
    queries: tuple[str, ...]
    stream_parser: Callable[[], _StreamParser]
    extra_headers: Callable[[web.Request], Mapping[str, str]] = _no_extra_headers


_APIS: dict[Api, _ApiSpec] = {
    'anthropic-messages': _ApiSpec(
        routes={
            '/v1/messages': '/v1/messages',
            '/messages': '/v1/messages',
            '/v1/messages/count_tokens': '/v1/messages/count_tokens',
            '/messages/count_tokens': '/v1/messages/count_tokens',
        },
        queries=('', 'beta=true'),
        stream_parser=_MessagesStream,
        extra_headers=_anthropic_headers,
    ),
    'openai-responses': _ApiSpec(
        routes={
            '/v1/responses': '/responses',
            '/responses': '/responses',
        },
        queries=('',),
        stream_parser=_ResponsesStream,
    ),
    'openai-chat-completions': _ApiSpec(
        routes={
            '/v1/chat/completions': '/chat/completions',
            '/chat/completions': '/chat/completions',
        },
        queries=('',),
        stream_parser=_ChatCompletionsStream,
    ),
}
