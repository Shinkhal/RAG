from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.services.email import send_welcome_email


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [200, 403, 429, 500])
async def test_resend_transport_and_failures(status):
    settings = SimpleNamespace(resend_api_key='test-key', smtp_from_email='hello@example.com')
    response = httpx.Response(status, request=httpx.Request('POST', 'https://api.resend.com/emails'))
    with (
        patch('app.services.email.get_settings', return_value=settings),
        patch('app.services.email.httpx.AsyncClient') as factory,
        patch('app.services.email.run_in_threadpool', new_callable=AsyncMock) as smtp,
    ):
        client = factory.return_value.__aenter__.return_value
        client.post.return_value = response
        if status == 200:
            await send_welcome_email('user@example.com', 'Jane', 'https://example.com')
        else:
            with pytest.raises(httpx.HTTPStatusError):
                await send_welcome_email('user@example.com', 'Jane', 'https://example.com')
        smtp.assert_not_awaited()
        payload = client.post.call_args.kwargs
        assert payload['headers']['Authorization'] == 'Bearer test-key'
        assert payload['json']['to'] == ['user@example.com']
        assert payload['json']['text'] and payload['json']['html']


@pytest.mark.asyncio
async def test_smtp_used_without_api_key():
    with (
        patch('app.services.email.get_settings', return_value=SimpleNamespace(resend_api_key='')),
        patch('app.services.email.run_in_threadpool', new_callable=AsyncMock) as smtp,
    ):
        await send_welcome_email('user@example.com', 'Jane', 'https://example.com')
        smtp.assert_awaited_once()
