"""Leased Redis email queue; all transitions are atomic over TCP or Upstash REST."""
import asyncio
import json
import time
import uuid

import httpx

from app.clients.redis_cache import redis_cache
from app.utils.logger import get_logger

logger = get_logger("email")
PREFIX = "rag:{email}:"
READY = PREFIX + "ready"
# A claim moves the due time to the lease deadline. Crashed workers are reclaimed.
ENQUEUE = """
if redis.call('EXISTS', KEYS[2]) == 1 then return 0 end
redis.call('SET', KEYS[2], ARGV[2], 'EX', 172800)
redis.call('ZADD', KEYS[1], ARGV[1], ARGV[3])
return 1
"""
CLAIM = """
local raw = redis.call('GET', KEYS[2])
if not raw then redis.call('ZREM', KEYS[1], ARGV[1]); return nil end
local due = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not due or tonumber(due) > tonumber(ARGV[2]) then return nil end
local job = cjson.decode(raw)
job.attempts = job.attempts + 1
job.owner = ARGV[3]
redis.call('SET', KEYS[2], cjson.encode(job), 'KEEPTTL')
redis.call('ZADD', KEYS[1], tonumber(ARGV[2]) + 120, ARGV[1])
return cjson.encode(job)
"""
FINISH = """
local raw = redis.call('GET', KEYS[2])
if not raw then return 0 end
local job = cjson.decode(raw)
if job.owner ~= ARGV[2] then return 0 end
redis.call('SET', KEYS[2], ARGV[3], 'EX', 172800)
if ARGV[4] == '0' then
 redis.call('ZREM', KEYS[1], ARGV[1])
else
 redis.call('ZADD', KEYS[1], ARGV[4], ARGV[1])
end
return 1
"""


async def enqueue_email(to_email, subject, template, context, *, job_id=None, expires_at=None, attempts=0):
    job_id = job_id or uuid.uuid4().hex
    now = time.time()
    job = dict(id=job_id, to=to_email, subject=subject, template=template,
               context=context, attempts=attempts, created_at=now,
               expires_at=expires_at or now + (25 * 60 if template == "password_reset" else 23 * 3600))
    try:
        added = await redis_cache.command("EVAL", ENQUEUE, 2, READY, PREFIX + job_id,
                                          now, json.dumps(job), job_id)
    except Exception as exc:
        logger.error("email.enqueue_failed job=%s template=%s error=%s", job_id, template, type(exc).__name__)
        raise
    if added:
        logger.info("email.queued job=%s template=%s", job_id, template)
    return job_id


async def process_email():
    ids = await redis_cache.command("ZRANGEBYSCORE", READY, "-inf", time.time(), "LIMIT", 0, 1)
    if not ids:
        return False
    job_id = ids[0]
    raw = await redis_cache.command("EVAL", CLAIM, 2, READY, PREFIX + job_id,
                                    job_id, time.time(), uuid.uuid4().hex)
    if not raw:
        return True
    job = json.loads(raw)
    from app.services.email_outbox import delivery_status, record_delivery
    state, retry_at, provider_id, error = "accepted", 0, None, None
    existing_status = await delivery_status(job)
    if not existing_status:
        await record_delivery(job_id, "sending", attempts=job["attempts"])
    logger.info("email.attempt job=%s template=%s attempt=%s", job_id, job['template'], job['attempts'])
    try:
        if existing_status:
            state = existing_status
        elif time.time() >= job['expires_at'] or job['attempts'] > 5:
            state = "expired" if time.time() >= job['expires_at'] else "failed"
        else:
            from app.services.email import deliver_templated_email
            provider_id = await asyncio.wait_for(deliver_templated_email(
                job['to'], job['subject'], job['template'], job['context'], job_id=job_id), timeout=60)
            logger.info("email.provider_accepted job=%s provider_id=%s", job_id, provider_id or "smtp")
    except Exception as exc:
        error = type(exc).__name__
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        if status:
            error = f"HTTP_{status}"
        permanent = status is not None and 400 <= status < 500 and status not in (408, 409, 429)
        state = "failed" if permanent or job['attempts'] >= 5 else "retry"
        if state == "retry":
            retry_at = time.time() + min(30 * 2 ** (job['attempts'] - 1), 900)
        logger.warning("email.send_failed job=%s attempt=%s status=%s error=%s outcome=%s",
                       job_id, job['attempts'], status, type(exc).__name__, state)
    await record_delivery(job_id, state, attempts=job['attempts'],
                          provider_id=provider_id, error=error, retry_at=retry_at)
    # Terminal records retain metadata only; reset URLs and recipients are removed.
    record = job if retry_at else dict(id=job_id, template=job['template'],
                                      attempts=job['attempts'], state=state)
    applied = await redis_cache.command("EVAL", FINISH, 2, READY, PREFIX + job_id,
                                        job_id, job['owner'], json.dumps(record), retry_at)
    logger.info("email.%s job=%s attempt=%s applied=%s", state, job_id, job['attempts'], applied)
    return True


async def consume_emails():
    logger.info("email.worker_started")
    try:
        while True:
            try:
                busy = await process_email()
                await asyncio.sleep(0.6 if busy else 10)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("email.worker_error error=%s", type(exc).__name__)
                await asyncio.sleep(10)
    finally:
        logger.info("email.worker_stopped")
