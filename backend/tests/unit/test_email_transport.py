from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.services.email import deliver_templated_email


async def send_welcome_email(to, name, url):
    return await deliver_templated_email(to, "Welcome", "welcome", {"first_name": name, "workspace_url": url}, job_id="test-job")


def test_resend_key_reuses_existing_smtp_password(monkeypatch):
    from app.config.env_config import EnvSettings

    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setenv("SMTP_HOST", "smtp.resend.com")
    monkeypatch.setenv("SMTP_PASSWORD", "re_test_key")
    assert EnvSettings().resend_api_key == "re_test_key"


@pytest.mark.asyncio
@pytest.mark.parametrize('status', [200, 403, 429, 500])
async def test_resend_transport_and_failures(status):
    settings = SimpleNamespace(resend_api_key='test-key', smtp_from_email='hello@example.com')
    response = httpx.Response(status, json={'id': 'provider-1'}, request=httpx.Request('POST', 'https://api.resend.com/emails'))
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
