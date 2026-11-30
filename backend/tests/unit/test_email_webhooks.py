import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api.email_webhooks import resend_webhook, verify_signature

SECRET = 'whsec_' + base64.b64encode(b'test-secret').decode()


def signed(body, timestamp=None):
    timestamp = str(timestamp or int(time.time()))
    signature = base64.b64encode(hmac.new(b'test-secret', b'msg.' + timestamp.encode() + b'.' + body,
                                        hashlib.sha256).digest()).decode()
    return {'svix-id': 'msg', 'svix-timestamp': timestamp, 'svix-signature': f'v1,{signature}'}


def test_signature_official_vector(monkeypatch):
    monkeypatch.setattr(time, 'time', lambda: 1731705121)
    assert verify_signature(b'{"event_type":"ping","data":{"success":true}}', {
        'svix-id': 'msg_loFOjxBNrRLzqYUf', 'svix-timestamp': '1731705121',
        'svix-signature': 'v1,rAvfW3dJ/X/qxhsaXPOyyCGmRKsaKWcsNccKXlIktD0='},
        'whsec_plJ3nmyCDGBKInavdOK15jsl')


def test_signature_tampering_and_expiry():
    body = b'{"type":"email.delivered"}'
    headers = signed(body)
    assert verify_signature(body, headers, SECRET)
    assert not verify_signature(body + b' ', headers, SECRET)
    assert not verify_signature(body, signed(body, int(time.time()) - 301), SECRET)
    assert not verify_signature(body, signed(body, int(time.time()) + 301), SECRET)
    assert not verify_signature(body, {}, SECRET)


@pytest.mark.asyncio
async def test_webhook_updates_and_replay(monkeypatch):
    monkeypatch.setenv('RESEND_WEBHOOK_SECRET', SECRET)
    row = SimpleNamespace(id='job', status='accepted', provider_event_at=None, context={'secret': 'redact'})
    db = AsyncMock()
    db.scalar.return_value = row
    now = datetime.now(UTC)

    async def invoke(event_type, when):
        body = json.dumps({'type': event_type, 'created_at': when.isoformat(),
                           'data': {'email_id': 'provider-id'}}).encode()
        request = Request({'type': 'http', 'headers': [(k.encode(), v.encode()) for k, v in signed(body).items()]},
                          receive=AsyncMock(return_value={'type': 'http.request', 'body': body, 'more_body': False}))
        return await resend_webhook(request, db)

    await invoke('email.delivered', now)
    assert row.status == 'delivered' and row.context == {} and row.delivered_at == now
    await invoke('email.delivered', now)
    db.commit.assert_awaited_once()
    await invoke('email.sent', now + timedelta(seconds=1))
    assert row.status == 'delivered'
    await invoke('email.complained', now + timedelta(seconds=2))
    assert row.status == 'complained'
    await invoke('email.delivered', now + timedelta(seconds=3))
    assert row.status == 'complained'
    db.scalar.return_value = None
    with pytest.raises(HTTPException) as exc:
        await invoke('email.delivered', now)
    assert exc.value.status_code == 503
