"""Transactional email intent and delivery audit records."""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.db.database import async_session
from app.db.models import Account, EmailOutbox
from app.utils.logger import get_logger

logger = get_logger('email')
ACTIVE = ('pending', 'queued', 'sending', 'retry')
TERMINAL = ('accepted', 'delivered', 'bounced', 'complained', 'failed', 'expired', 'suppressed')


async def stage_email(db, to_email, subject, template, context, *, job_id=None):
    job_id = job_id or uuid.uuid4().hex
    now = datetime.now(UTC)
    await db.execute(insert(EmailOutbox).values(
        id=job_id, recipient=to_email, subject=subject, template=template, context=context,
        status='pending', attempts=0, created_at=now, updated_at=now,
        expires_at=now + (timedelta(minutes=25) if template == 'password_reset' else timedelta(hours=23)),
    ).on_conflict_do_nothing(index_elements=['id']))
    logger.info('email.staged job=%s template=%s', job_id, template)
    return job_id


async def dispatch_outbox():
    from app.services.email_queue import enqueue_email
    async with async_session() as db:
        rows = (await db.scalars(select(EmailOutbox).where(
            EmailOutbox.status.in_(ACTIVE),
            or_(EmailOutbox.status == 'pending', EmailOutbox.updated_at < datetime.now(UTC) - timedelta(minutes=2))).order_by(EmailOutbox.updated_at)
            .limit(20).with_for_update(skip_locked=True))).all()
        for row in rows:
            if row.expires_at <= datetime.now(UTC):
                row.status, row.context = 'expired', {}
            else:
                await enqueue_email(row.recipient, row.subject, row.template, row.context,
                                    job_id=row.id, expires_at=row.expires_at.timestamp(), attempts=row.attempts)
                if row.status == 'pending':
                    row.status = 'queued'
            row.updated_at = datetime.now(UTC)
        await db.commit()


async def record_delivery(job_id, status, *, attempts=0, provider_id=None, error=None, retry_at=0):
    async with async_session() as db:
        values = dict(status=status, attempts=attempts, last_error=error,
                      updated_at=datetime.now(UTC),
                      next_attempt_at=datetime.fromtimestamp(retry_at, UTC) if retry_at else None)
        if provider_id:
            values['provider_id'] = provider_id
        if status == 'accepted':
            values['accepted_at'] = datetime.now(UTC)
        if status in TERMINAL:
            values['context'] = {}
        await db.execute(update(EmailOutbox).where(
            EmailOutbox.id == job_id, EmailOutbox.status.not_in(TERMINAL),
            EmailOutbox.attempts <= attempts).values(**values))
        await db.commit()


async def consume_outbox():
    import asyncio

    while True:
        try:
            await dispatch_outbox()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error('email.outbox_error error=%s', type(exc).__name__)
        await asyncio.sleep(10)


async def delivery_status(job):
    """Prevent resending terminal jobs and honor opt-outs at delivery time."""
    from app.services.preferences import current_preferences
    async with async_session() as db:
        row = await db.get(EmailOutbox, job['id'])
        if row is None:
            return 'suppressed'
        if row.status in TERMINAL:
            return row.status
        blocked = await db.scalar(select(EmailOutbox.id).where(
            EmailOutbox.recipient == job['to'],
            or_(EmailOutbox.status.in_(['bounced', 'complained']),
                (EmailOutbox.status == 'suppressed') & EmailOutbox.provider_event_at.is_not(None))).limit(1))
        if blocked:
            return 'suppressed'
        if job['template'] == 'usage_alert':
            account = await db.scalar(select(Account).where(Account.email == job['to']))
            if not account or not account.is_active or not current_preferences(account).email_notifications:
                return 'suppressed'
    return None
