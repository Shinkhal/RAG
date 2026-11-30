"""Signed Resend delivery receipts. No recipient data or raw body is logged."""
import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.env_config import optional
from app.db import get_session
from app.db.models import EmailOutbox
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger('email')
EVENTS = {'email.sent': 'accepted', 'email.delivered': 'delivered',
          'email.bounced': 'bounced', 'email.complained': 'complained',
          'email.failed': 'failed', 'email.suppressed': 'suppressed'}


def verify_signature(body, headers, secret):
    try:
        timestamp = headers['svix-timestamp']
        if abs(time.time() - int(timestamp)) > 300:
            return False
        key = base64.b64decode(secret.removeprefix('whsec_'), validate=True)
        content = f"{headers['svix-id']}.{timestamp}.".encode() + body
        signature = base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode()
        return any(hmac.compare_digest(part, f'v1,{signature}')
                   for part in headers['svix-signature'].split())
    except (KeyError, ValueError, TypeError):
        return False


@router.post('/resend')
async def resend_webhook(request: Request, db: AsyncSession = Depends(get_session)):
    secret = optional('RESEND_WEBHOOK_SECRET')
    if not secret:
        raise HTTPException(503, 'Email webhook is not configured')
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 65536:
            raise HTTPException(413, 'Payload too large')
    if not verify_signature(bytes(body), request.headers, secret):
        logger.warning('email.webhook_invalid_signature')
        raise HTTPException(400, 'Invalid webhook signature')
    try:
        event = json.loads(body)
        state = EVENTS.get(event['type'])
        if state is None:
            return {'ok': True}
        provider_id = event['data']['email_id']
        event_at = datetime.fromisoformat(event['created_at'].replace('Z', '+00:00'))
        if event_at.tzinfo is None or not isinstance(provider_id, str):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, 'Invalid webhook payload') from None
    row = await db.scalar(select(EmailOutbox).where(
        EmailOutbox.provider_id == provider_id).with_for_update())
    if row is None:
        # Provider acceptance may race this webhook; ask Resend to retry.
        raise HTTPException(503, 'Email acceptance has not been recorded yet')
    if row.provider_event_at and event_at <= row.provider_event_at:
        return {'ok': True}
    # A late sent event must never undo delivery/bounce/complaint evidence.
    if state == 'accepted' and row.status in ('delivered', 'bounced', 'complained', 'failed', 'suppressed'):
        return {'ok': True}
    if row.status == 'complained' or (row.status in ('bounced', 'suppressed') and state == 'delivered'):
        return {'ok': True}
    row.status, row.provider_event_at = state, event_at
    row.updated_at, row.context = datetime.now(UTC), {}
    if state == 'delivered':
        row.delivered_at = event_at
    await db.commit()
    logger.info('email.webhook job=%s status=%s', row.id, state)
    return {'ok': True}
