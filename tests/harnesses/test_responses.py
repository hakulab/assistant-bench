import asyncio

import pytest
from openai.types.responses import Response

from assistant_bench.harnesses.endpoint import Endpoint
from assistant_bench.harnesses.native import ITEMS_KEY, NativeCompletionError
from assistant_bench.harnesses.responses import ResponseResult, response_input
from support import StubEndpoint, response


pytestmark = pytest.mark.usefixtures('begun_trial')


class TestResponseResult:
    @pytest.mark.parametrize(
        ('status', 'reason', 'refusal', 'error', 'tool', 'finish'),
        [
            ('failed', None, None, True, False, 'error'),
            ('queued', None, None, False, False, 'queued'),
            ('cancelled', None, None, False, False, 'cancelled'),
            ('incomplete', 'content_filter', None, False, False, 'content_filter'),
            ('incomplete', None, None, False, False, 'incomplete'),
            ('completed', None, 'I cannot answer.', False, False, 'refusal'),
            ('completed', None, None, True, False, 'error'),
            ('completed', None, None, False, True, 'unexpected_content'),
            ('cancelled', None, None, False, True, 'cancelled'),
        ],
        ids=[
            'failed',
            'queued',
            'cancelled',
            'filtered',
            'unknown-incomplete',
            'refused',
            'error-with-completed-status',
            'function-call',
            'cancelled-function-call',
        ],
    )
    def test_classifies_unusable_responses_and_records_diagnostics(
        self,
        status: str,
        reason: str | None,
        refusal: str | None,
        error: bool,
        tool: bool,
        finish: str,
    ) -> None:
        payload = response(
            'Partial answer.',
            status=status,
            incomplete_reason=reason,
            refusal=refusal,
        )
        if error:
            payload['error'] = {'code': 'server_error', 'message': 'Unavailable.'}
        if tool:
            payload['output'].append(
                {
                    'id': 'fc-1',
                    'type': 'function_call',
                    'call_id': 'call-1',
                    'name': 'read_file',
                    'arguments': '{"path":"greeting.txt"}',
                    'status': 'completed',
                }
            )
        sdk = Response.model_validate(payload)
        result = ResponseResult(sdk, 'req-1')

        with pytest.raises(NativeCompletionError):
            result.check(complete=True)

        details = result.details
        assert details['finish_reason'] == finish
        assert details['response_status'] == status
        assert details['request_id'] == 'req-1'
        assert details['response_model'] == 'large-2026'
        assert details['reasoning_tokens'] == 25
        assert details['incomplete_reason'] == reason
        assert details['refusals'] == ([refusal] if refusal else [])
        assert details['response_error'] == payload['error']


class TestResponseInput:
    def test_round_trips_sdk_items_and_tool_call_ids_without_flattening(
        self, endpoint: StubEndpoint
    ) -> None:
        payload = response(None)
        payload['output'] = [
            {
                'id': 'rs-1',
                'type': 'reasoning',
                'summary': [],
                'encrypted_content': 'opaque-reasoning-content',
            },
            {
                'id': 'fc-1',
                'type': 'function_call',
                'call_id': 'call-1',
                'name': 'read_file',
                'arguments': '{"path":"greeting.txt"}',
                'status': 'completed',
            },
        ]
        sdk = Response.model_validate(payload)
        result = ResponseResult(sdk, 'req-1')
        tool_output = {
            'type': 'function_call_output',
            'call_id': 'call-1',
            'output': 'hello',
        }

        restored = response_input(
            [
                {'role': 'assistant', 'content': '', ITEMS_KEY: result.items},
                {'role': 'tool', 'content': '', ITEMS_KEY: [tool_output]},
            ],
            'Continue.',
        )

        endpoint.response = response('Continued.')

        configured = Endpoint.read(endpoint.env.get, 'openai-responses')

        async def replay() -> None:
            async with configured.client('openai-responses') as client:
                await client.responses.create(
                    model='acme/large', input=restored, store=False
                )

        asyncio.run(replay())

        (sent,) = endpoint.requests
        assert sent.body['input'] == [
            *payload['output'],
            tool_output,
            {'role': 'user', 'content': 'Continue.'},
        ]
        with pytest.raises(NativeCompletionError, match='function call'):
            result.check(complete=True)
