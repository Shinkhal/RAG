from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.concurrency import run_in_threadpool

from app.config.env_config import get_settings

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates" / "emails"

_jinja_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html", "xml"]),
)


def render_email_template(template_name: str, context: dict[str, Any]) -> tuple[str, str]:
    """Render both plain-text (.txt) and HTML (.html) email templates."""
    text_body = _jinja_env.get_template(f"{template_name}.txt").render(**context)
    html_body = _jinja_env.get_template(f"{template_name}.html").render(**context)
    return text_body, html_body


def _send_smtp_sync(to_email: str, subject: str, text_body: str, html_body: str) -> None:
    settings = get_settings()
    if not settings.smtp_host or not settings.smtp_user or not settings.smtp_password:
        raise RuntimeError(
            "SMTP is not configured. Set SMTP_HOST, SMTP_USER, and SMTP_PASSWORD in your environment."
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    if settings.smtp_port == 465 and not settings.smtp_use_tls:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        if settings.smtp_use_tls:
            server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


async def deliver_templated_email(
    to_email: str, subject: str, template_name: str, context: dict[str, Any], *, job_id: str | None = None
) -> str | None:
    text_body, html_body = render_email_template(template_name, context)
    settings = get_settings()
    if settings.resend_api_key:
        if not settings.smtp_from_email:
            raise RuntimeError("Set SMTP_FROM_EMAIL to a verified Resend sender.")
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.resend_api_key}",
                         **({"Idempotency-Key": job_id} if job_id else {})},
                json={
                    "from": settings.smtp_from_email,
                    "to": [to_email],
                    "subject": subject,
                    "text": text_body,
                    "html": html_body,
                },
            )
            response.raise_for_status()
        return response.json().get("id")
    await run_in_threadpool(_send_smtp_sync, to_email, subject, text_body, html_body)


async def send_templated_email(to_email, subject, template_name, context, *, job_id=None, db=None):
    from app.services.email_outbox import stage_email
    if db is not None:
        return await stage_email(db, to_email, subject, template_name, context, job_id=job_id)
    from app.db.database import async_session
    async with async_session() as session:
        result = await stage_email(session, to_email, subject, template_name, context, job_id=job_id)
        await session.commit()
        return result


async def send_password_reset_email(
    to_email: str, first_name: str, reset_url: str, expires_minutes: int = 30, *, db=None
) -> None:
    await send_templated_email(
        to_email=to_email,
        db=db,
        subject="Reset your RAG Workspace password",
        template_name="password_reset",
        context={
            "preheader": f"Reset your RAG Workspace password (link valid for {expires_minutes} minutes).",
            "first_name": first_name,
            "reset_url": reset_url,
            "expires_minutes": expires_minutes,
        },
    )


async def send_welcome_email(to_email: str, first_name: str, workspace_url: str, *, db=None) -> None:
    await send_templated_email(
        to_email=to_email,
        db=db,
        subject="Welcome to RAG Workspace",
        template_name="welcome",
        context={
            "preheader": "Your private document workspace is ready.",
            "first_name": first_name,
            "workspace_url": workspace_url,
        },
    )


async def send_password_changed_email(to_email: str, first_name: str, login_url: str, *, db=None) -> None:
    await send_templated_email(
        to_email=to_email,
        db=db,
        subject="Your RAG Workspace password was changed",
        template_name="password_changed",
        context={
            "preheader": "Your password was recently changed.",
            "first_name": first_name,
            "login_url": login_url,
        },
    )


async def send_usage_alert_email(
    to_email: str,
    first_name: str,
    summary: str,
    workspace_url: str,
    heading: str = "Your workspace usage summary",
    uploads_used: int | None = None,
    uploads_limit: int | None = None,
    queries_used: int | None = None,
    queries_limit: int | None = None,
    period_label: str = "",
    db=None,
    job_id=None,
) -> None:
    context: dict[str, Any] = {
        "preheader": summary,
        "first_name": first_name,
        "heading": heading,
        "summary": summary,
        "workspace_url": workspace_url,
        "period_label": period_label,
    }
    if uploads_used is not None:
        context["uploads_used"] = uploads_used
    if uploads_limit is not None:
        context["uploads_limit"] = uploads_limit
    if queries_used is not None:
        context["queries_used"] = queries_used
    if queries_limit is not None:
        context["queries_limit"] = queries_limit

    await send_templated_email(
        to_email=to_email,
        db=db,
        subject=f"RAG Workspace — {heading}",
        template_name="usage_alert",
        job_id=job_id,
        context=context,
    )
