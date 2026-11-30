from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.responses import Response

from app.api.auth import PasswordChangeRequest, SignupCredentials, change_password, signup
from app.services.usage_email import notify_upload_limit


@pytest.mark.asyncio
async def test_signup_stages_before_session_commit():
    db = AsyncMock()
    db.add = MagicMock()
    with (
        patch('app.api.auth.run_in_threadpool', AsyncMock(return_value='hash')),
        patch('app.api.auth.send_welcome_email', AsyncMock()) as welcome,
        patch('app.api.auth._start_session', AsyncMock()) as start,
    ):
        await signup(SignupCredentials(first_name='Test', last_name='User', email='test@example.com', password='Newpassword8!'),
                     MagicMock(), Response(), db)
        welcome.assert_awaited_once()
        assert welcome.call_args.kwargs['db'] is db
        assert welcome.call_args.args[2].endswith('/workspace')
        start.assert_awaited_once()


@pytest.mark.asyncio
async def test_change_password_stages_security_email():
    db = AsyncMock()
    account = SimpleNamespace(id='account', email='test@example.com', first_name='Test', password_hash='old')
    with (
        patch('app.api.auth.run_in_threadpool', AsyncMock(side_effect=[True, 'new-hash'])),
        patch('app.api.auth.send_password_changed_email', AsyncMock()) as changed,
        patch('app.api.auth._start_session', AsyncMock()),
    ):
        await change_password(PasswordChangeRequest(current_password='Oldpassword8!', new_password='Newpassword8!'),
                              MagicMock(), Response(), account, db)
        changed.assert_awaited_once()
        assert changed.call_args.kwargs['db'] is db
        db.commit.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('enabled', [True, False])
async def test_usage_alert_honors_preferences(enabled):
    db = AsyncMock()
    db.scalar.return_value = SimpleNamespace(email='test@example.com', first_name='Test')
    with (
        patch('app.services.usage_email.current_preferences', return_value=SimpleNamespace(email_notifications=enabled)),
        patch('app.services.usage_email.send_usage_alert_email', AsyncMock()) as send,
    ):
        await notify_upload_limit(db, 'account')
        assert send.await_count == int(enabled)
        if enabled:
            assert send.call_args.kwargs['job_id'].startswith('upload-limit-account-')
