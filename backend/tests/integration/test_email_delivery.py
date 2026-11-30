"""Opt-in real Postgres/Redis tests; use disposable databases only."""
import asyncio
import json
import os
import time
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
import redis.asyncio as redis
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Account, EmailOutbox
from app.services import email, email_outbox, email_queue

pytestmark = pytest.mark.skipif(not os.getenv('EMAIL_TEST_DATABASE_URL'), reason='Requires isolated email test services')


@pytest.mark.asyncio
async def test_real_queue_lifecycle(monkeypatch):
    engine = create_async_engine(os.environ['EMAIL_TEST_DATABASE_URL'])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    client = redis.from_url(os.environ['EMAIL_TEST_REDIS_URL'], decode_responses=True)
    monkeypatch.setattr(email_outbox, 'async_session', sessions)
    monkeypatch.setattr(email_queue.redis_cache, 'command', client.execute_command)
    sender = AsyncMock(return_value='provider-test')
    monkeypatch.setattr(email, 'deliver_templated_email', sender)
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Account.__table__.create(c, checkfirst=True))
    async with sessions() as db:
        await db.execute(delete(EmailOutbox))
        await db.commit()
    # Delete only this isolated test namespace.
    keys = await client.keys(email_queue.PREFIX + '*')
    if keys:
        await client.delete(*keys)

    async def stage(job_id, expires=False):
        async with sessions() as db:
            await email_outbox.stage_email(db, 'test@example.com', 'Welcome', 'welcome',
                                          {'first_name': 'Test'}, job_id=job_id)
            if expires:
                await db.execute(update(EmailOutbox).where(EmailOutbox.id == job_id).values(
                    expires_at=datetime.now(UTC) - timedelta(seconds=1)))
            await db.commit()

    async def row(job_id):
        async with sessions() as db:
            return await db.get(EmailOutbox, job_id)

    # Rollback cannot produce an email.
    async with sessions() as db:
        await email_outbox.stage_email(db, 'test@example.com', 'Welcome', 'welcome', {}, job_id='rollback')
        await db.rollback()
    assert await row('rollback') is None

    await stage('success')
    await email_outbox.dispatch_outbox()
    assert (await row('success')).status == 'queued'
    await asyncio.gather(*(email_queue.process_email() for _ in range(5)))
    assert sender.await_count == 1
    delivered = await row('success')
    assert delivered.status == 'accepted' and delivered.provider_id == 'provider-test'
    assert delivered.context == {}
    assert await client.zcard(email_queue.READY) == 0
    assert 'test@example.com' not in await client.get(email_queue.PREFIX + 'success')

    # Duplicate staging retains the original terminal record.
    await stage('success')
    await email_outbox.dispatch_outbox()
    assert (await row('success')).status == 'accepted'

    sender.reset_mock()
    sender.side_effect = httpx.ConnectTimeout('secret must not be logged')
    await stage('retry')
    await email_outbox.dispatch_outbox()
    for attempt in range(1, 6):
        await client.zadd(email_queue.READY, {'retry': time.time() - 1})
        await email_queue.process_email()
        record = await row('retry')
        assert record.attempts == attempt
        assert record.status == ('failed' if attempt == 5 else 'retry')
        assert record.last_error == 'ConnectTimeout'
    assert (await row('retry')).context == {}

    # Permanent provider failures do not retry.
    response = httpx.Response(403, request=httpx.Request('POST', 'https://api.resend.com/emails'))
    sender.side_effect = httpx.HTTPStatusError('forbidden', request=response.request, response=response)
    await stage('permanent')
    await email_outbox.dispatch_outbox()
    await email_queue.process_email()
    assert (await row('permanent')).status == 'failed'
    assert (await row('permanent')).attempts == 1

    # Expired intents never send.
    sender.reset_mock()
    await stage('expired', expires=True)
    await email_outbox.dispatch_outbox()
    assert (await row('expired')).status == 'expired'
    sender.assert_not_awaited()

    # A worker dying after claim is recoverable, and stale owners cannot ack.
    sender.side_effect = None
    sender.return_value = 'provider-recovered'
    await stage('crash')
    await email_outbox.dispatch_outbox()
    raw = await client.execute_command('EVAL', email_queue.CLAIM, 2, email_queue.READY,
                                      email_queue.PREFIX + 'crash', 'crash', time.time(), 'old-owner')
    assert json.loads(raw)['attempts'] == 1
    assert not await email_queue.process_email()
    await client.zadd(email_queue.READY, {'crash': time.time() - 1})
    await email_queue.process_email()
    assert (await row('crash')).status == 'accepted'
    assert (await row('crash')).attempts == 2
    assert await client.execute_command('EVAL', email_queue.FINISH, 2, email_queue.READY,
                                        email_queue.PREFIX + 'crash', 'crash', 'old-owner', '{}', 0) == 0

    # Redis outage leaves a recoverable pending database intent.
    await stage('outage')
    monkeypatch.setattr(email_queue.redis_cache, 'command', AsyncMock(side_effect=ConnectionError()))
    with pytest.raises(ConnectionError):
        await email_outbox.dispatch_outbox()
    assert (await row('outage')).status == 'pending'
    monkeypatch.setattr(email_queue.redis_cache, 'command', client.execute_command)
    await email_outbox.dispatch_outbox()
    # Losing a Redis job is repaired by the dispatcher.
    await client.delete(email_queue.PREFIX + 'outage')
    async with sessions() as db:
        await db.execute(update(EmailOutbox).where(EmailOutbox.id == 'outage').values(
            updated_at=datetime.now(UTC) - timedelta(minutes=3)))
        await db.commit()
    await email_outbox.dispatch_outbox()
    assert await client.get(email_queue.PREFIX + 'outage')
    # Verify Upstash REST request encoding with the actual Redis Lua implementation.
    from app.clients.redis_cache import RedisCache
    from app.services import email_queue as queue_module
    rest_cache = object.__new__(RedisCache)
    rest_cache._mode = 'rest'
    rest_cache._rest_url = 'https://redis.test'
    async def rest_handler(request):
        result = await client.execute_command(*json.loads(request.content))
        return httpx.Response(200, json={'result': result})
    rest_cache._http_client = httpx.AsyncClient(transport=httpx.MockTransport(rest_handler))
    monkeypatch.setattr(queue_module.redis_cache, 'command', rest_cache.command)
    await stage('rest')
    await email_outbox.dispatch_outbox()
    assert (await row('rest')).status == 'queued'
    await rest_cache._http_client.aclose()

    # Real SQL delivery receipts keep terminal evidence monotonic.
    import base64
    import hashlib
    import hmac

    from starlette.requests import Request

    from app.api.email_webhooks import resend_webhook
    secret = b'local-test-key'
    monkeypatch.setenv('RESEND_WEBHOOK_SECRET', 'whsec_' + base64.b64encode(secret).decode())
    body = json.dumps({'type': 'email.delivered', 'created_at': datetime.now(UTC).isoformat(),
                       'data': {'email_id': 'provider-test'}}).encode()
    timestamp = str(int(time.time()))
    signature = base64.b64encode(hmac.new(secret, b'msg.' + timestamp.encode() + b'.' + body,
                                         hashlib.sha256).digest()).decode()
    request = Request({'type': 'http', 'headers': [(b'svix-id', b'msg'),
                      (b'svix-timestamp', timestamp.encode()),
                      (b'svix-signature', ('v1,' + signature).encode())]},
                      receive=AsyncMock(return_value={'type': 'http.request', 'body': body, 'more_body': False}))
    async with sessions() as db:
        await resend_webhook(request, db)
    assert (await row('success')).status == 'delivered'
    await email_outbox.record_delivery('success', 'retry', attempts=5)
    assert (await row('success')).status == 'delivered'
    await client.aclose()
    await engine.dispose()
