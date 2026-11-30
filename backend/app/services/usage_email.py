"""Notify once per upload-rate window when a user reaches its limit."""
import time

from sqlalchemy import select

from app.config.env_config import get_settings
from app.db.models import Account
from app.services.email import send_usage_alert_email
from app.services.preferences import current_preferences
from app.utils.logger import get_logger

logger = get_logger('email')


async def notify_upload_limit(db, user_id):
    try:
        account = await db.scalar(select(Account).where(Account.id == user_id, Account.is_active.is_(True)))
        if not account or not current_preferences(account).email_notifications:
            return
        settings = get_settings()
        await send_usage_alert_email(
            account.email, account.first_name, 'You have reached your hourly upload limit.',
            f'{settings.frontend_url}/workspace', heading='Hourly upload limit reached',
            uploads_used=settings.max_uploads_per_hour, uploads_limit=settings.max_uploads_per_hour,
            period_label='Hourly upload allowance', db=db,
            job_id=f'upload-limit-{user_id}-{int(time.time() // 3600)}')
        await db.commit()
    except Exception as exc:
        await db.rollback()
        logger.error('email.usage_stage_failed error=%s', type(exc).__name__)
