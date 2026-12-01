# Deployment

```
browser ──▶ Vercel (static SPA + /api rewrite)
                │
                ▼
        FastAPI container ──▶ Supabase (Postgres + pgvector)
                │              Cloudinary (document bytes)
                │              Upstash (Redis / rate limits)
                └──────────────▶ Gemini / Groq
```

The browser only talks to the Vercel domain. `/api/*` is rewritten to the backend,
so the session cookie stays first-party and no CORS configuration is needed.

## 1. Frontend on Vercel

The supported production shape is a single-origin FastAPI deployment: build the
frontend and serve `frontend/dist` from FastAPI. This preserves relative `/api`
requests and first-party session cookies without a proxy.

If the frontend is hosted separately on Vercel, add this exact rewrite to the
Vercel project configuration before deploying (the backend URL is deployment-
specific and is intentionally not committed):

```json
{ "source": "/api/:path*", "destination": "https://YOUR_BACKEND_HOST/api/:path*" }
```

| Setting | Value |
| --- | --- |
| Repository | this repo |
| **Root Directory** | `frontend` |
| Framework Preset | Vite (auto-detected) |
| Install Command | `npm ci` (from `vercel.json`) |
| Build Command | `npm run build` (from `vercel.json`) |
| Output Directory | `dist` (from `vercel.json`) |
| Node.js Version | 20.x or 22.x (`engines` requires ≥20.19 / ≥22.12) |

No frontend environment variables are required — the app uses relative
`/api/v1/...` paths. Vercel deep links are handled by the SPA rewrites in
`vercel.json`; API routing must point at the concrete backend host as shown
above. Do not use a Vercel-only deployment without that rewrite or the
single-origin FastAPI setup.

## 2. Backend container

There are two Dockerfiles:

| File | Context | Contents |
| --- | --- | --- |
| `backend/Dockerfile` | `backend/` | API only, no frontend builds |
| `Dockerfile` | repository root | API + both Vite apps, served at `/workspace` and `/admin` |

For the admin portal, use the root image so `/admin` is served on the same
origin as `/api/v1/admin/*`:

```bash
# from the repository root
docker build -t rag-api .
docker run --rm -p 8000:8000 --env-file backend/.env rag-api
curl http://127.0.0.1:8000/health
```

The backend-only image remains available for deployments that do not host the
admin portal:

```bash
cd backend
docker build -t rag-api .
docker run --rm -p 8000:8000 --env-file .env rag-api
```

Both images apply pending migrations on boot, then start uvicorn on `$PORT`
(default `8000`). To run the portal locally, build both frontends
(`npm ci && npm run build` from `frontend/` and `admin/`) before starting
FastAPI. Create the first administrator from `backend/` after the database
migration has run:

```bash
python -m app.admin.create --email admin@example.com --name "Platform Admin" --role superadmin
```

The command securely prompts for a password; no default account or bootstrap
secret is created. Admin sign-ins use a separate HttpOnly session cookie and
are limited to five attempts per IP per minute.

Once signed in, the portal's **Settings** page toggles the retrieval and
ingestion feature flags (`ENABLE_BM25`, `ENABLE_RERANKING`,
`ENABLE_QUERY_REWRITING`, `ENABLE_PARENT_CONTEXT`, `ENABLE_PDF_OCR`) without a
redeploy. Overrides are stored in the `rag_app_settings` table and reach every
worker within about 10 seconds; env vars stay as the fallback and a reset
restores them. The Settings page requires the `superadmin` role and every change
is audited.

Pick one host:

| Host | Notes |
| --- | --- |
| **Hugging Face Spaces** (Docker, free) | 2 vCPU / 16 GB RAM. For the full admin-enabled image, put the repository root at the Space root and keep `Dockerfile` there; alternatively put `backend/` at the root and use `backend/Dockerfile` (no admin portal). Add `README.md` front-matter `sdk: docker` and `app_port: 8000`, set secrets in the Space settings. Free Spaces sleep after ~48 h idle. |
| **Cloud Run** (free tier) | Use `gcloud run deploy rag-api --source . --region <region> --memory 2Gi --cpu 1 --allow-unauthenticated --set-env-vars APP_ENV=production` to build the root Dockerfile and include `/admin`. Use `--source backend` only for the backend-only image. Add the rest of the env vars via `--set-secrets` or the console. Set `--min-instances 1` to keep the in-process ingest worker running. |
| **Oracle Cloud Always Free** | 4 OCPU / 24 GB ARM. Run the container with `docker run -d --restart unless-stopped --env-file backend/.env -p 8000:8000 rag-api` behind Caddy/nginx for TLS. No sleeping. |

Sizing notes:

- `ENABLE_RERANKING=false` (default) is required for the slim image; enabling it
  needs `sentence-transformers` + `torch` and the full `requirements.txt`.
- `ENABLE_PDF_OCR=true` needs the `tesseract-ocr` OS package added to the Dockerfile.
- The ingestion worker runs inside the API process. With scale-to-zero hosts, queued
  uploads only advance while an instance is awake.

## 3. Environment

```dotenv
APP_ENV=production
PORT=8000
TRUST_PROXY_HEADERS=true

DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
DATABASE_NULL_POOL=true

CLOUDINARY_CLOUD_NAME=...
CLOUDINARY_API_KEY=...
CLOUDINARY_API_SECRET=...

REDIS_URL=rediss://...
# or: UPSTASH_REDIS_REST_URL=... UPSTASH_REDIS_REST_TOKEN=...

GEMINI_API_KEY=...
GROQ_API_KEY=...            # optional; Gemini is the fallback
FRONTEND_URL=https://<project>.vercel.app

MAX_UPLOAD_SIZE_MB=4
MAX_PDF_SIZE_MB=4
LOG_TO_FILE=false
LOG_FORMAT=json
```

- `APP_ENV=production` fails startup fast if Cloudinary or Redis are unhealthy, and
  switches the session cookie to `__Host-rag_session` (HTTPS only).
- `TRUST_PROXY_HEADERS=true` is what keeps rate limits per-user: without it every
  request behind the Vercel rewrite shares Vercel's IP. Leave it `false` when the
  app is exposed directly, otherwise clients can spoof `X-Forwarded-For`.
- Uploads are capped at 4 MB because Vercel rewrites reject bodies above ~4.5 MB.
  Raise both limits only if you bypass the proxy for uploads.
- Supabase free projects pause after ~7 days of inactivity. Startup fails when the
  database is unreachable, so keep the project warm with a scheduled `/health` ping
  or raise `DATABASE_CONNECT_TIMEOUT_SECONDS`.

## 4. Supabase migrations

Production does not migrate automatically. Run once against the **session-mode**
pooler (port 5432) before the first deploy:

```bash
cd backend
APP_ENV=production \
DATABASE_URL='postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require' \
python -m app.db.migrate
```

Verify:

```sql
SELECT filename FROM schema_migrations ORDER BY filename;   -- 001 … 011
SELECT count(*) FROM chunks;                               -- confirms the vector type resolves
```

`001_init.sql` creates the `pgvector` extension. If you enabled pgvector from the
Supabase dashboard instead, it lands in the `extensions` schema — add it to the
search path first:

```sql
ALTER DATABASE postgres SET search_path TO "$user", public, extensions;
```

Also revoke the auto-generated PostgREST access, since `public` tables have no RLS
policies yet:

```sql
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
```

## 5. Smoke test after deploying

- [ ] `https://<project>.vercel.app/` loads the landing page
- [ ] `/workspace`, `/profile`, `/login` load on a hard refresh (SPA rewrites)
- [ ] `/api/v1/auth/me` returns 401 rather than an HTML page (proxy works)
- [ ] Sign up → `__Host-rag_session` cookie is stored on the Vercel domain
- [ ] Create a notebook, upload a PDF under 4 MB, wait for `ready`
- [ ] Ask a question and confirm citations render
- [ ] Profile page shows the notebook sidebar; theme toggle survives a reload
- [ ] `https://<backend>/health` reports `"database":"ready"` and `"redis":"connected"`
- [ ] Log in twice in quick succession and confirm `X-RateLimit-Remaining` drops per
      user instead of being shared (proxy IP fix)

## Rollback

- Vercel: **Deployments → … → Promote to Production**.
- Cloud Run: **Revisions → route traffic to the previous revision**.
- Hugging Face Spaces: revert the Space commit.
- Database: restore a Supabase backup or branch; migrations are append-only.

## Email on Render

Set `RESEND_API_KEY` to your Resend API key to send all templated mail over
HTTPS. If you already store the Resend API key as `SMTP_PASSWORD`, the app
reuses it automatically when `SMTP_HOST=smtp.resend.com`; no rename is required.
Keep `SMTP_FROM_EMAIL` set to an
address on your verified Resend domain and `FRONTEND_URL` set to your public
frontend origin for password reset links. Resend uses the same API key as its
SMTP password; configure it in Render secrets, never in source control.

Render Free services block SMTP ports 25, 465, and 587. After deploying, test
a new signup and a password reset and check Resend delivery events and the
recipient inbox. An HTTP 200 reset response deliberately does not disclose
account existence or guarantee email delivery.

### Durable email delivery and audit

Apply migrations before starting the new version (`python -m app.db.migrate`);
the Docker entrypoint already does this. The migration creates `email_outbox`
and the PostgreSQL enum `email_delivery_status`. The table is backend-only,
with RLS enabled and no anonymous/authenticated Data API access.

Account signup, password reset requests, and password changes write email
intents in the same transaction as their account/token change. A dispatcher
copies pending intents to Upstash Redis using `UPSTASH_REDIS_REST_URL` and
`UPSTASH_REDIS_REST_TOKEN` (the existing Redis settings). Redis uses atomic Lua
scripts, a due-time sorted set, 120-second leases, and owner-checked acknowledgments.
No blocking Redis commands are required. The dispatcher repairs missing Redis
jobs; terminal ingestion notifications are reconciled after interrupted workers.
Ingestion status changes do not create email outbox records.

The API starts both email loops. For continuous delivery when the web service
sleeps, use an always-on Render Background Worker with command
`python -m app.workers.email`, using the same backend environment. Multiple
workers safely share the queue. A sleeping Free web service cannot process
queued mail until it wakes up; storing a job does not wake Render.

Retries: up to five attempts with 30/60/120/240-second backoff. Permanent HTTP
4xx failures (except 408/409/429) stop immediately. Resend uses the outbox ID
as its idempotency key. SMTP fallback remains at-least-once and can duplicate
an email if its acknowledgement is lost; use Resend HTTPS in production.
Reset jobs expire after 25 minutes; other jobs after 23 hours, within Resend's
24-hour idempotency window. Failed/expired jobs retain audit metadata but are
not automatically replayed. Request a fresh password reset for expired links.

Configure a Resend webhook at `/api/v1/webhooks/resend` on the backend domain,
and put its signing secret in `RESEND_WEBHOOK_SECRET`. Subscribe to
`email.sent`, `email.delivered`, `email.bounced`, `email.complained`,
`email.failed`, and `email.suppressed`. Signature verification checks the raw
body, signed timestamp (five-minute tolerance), and constant-time HMAC comparison.
Repeated/older events do not roll back recorded delivery status.

Status flow: `pending → queued → sending → accepted → delivered`.
Failures use `retry`, `failed`, `expired`, `bounced`, `complained`, or `suppressed`.
`accepted` means the provider accepted the send; `delivered` means the recipient
mail server accepted it, not that the user opened it or it reached the inbox.
Without webhooks, successful sends remain `accepted`.

All five templates have triggers: signup welcome; forgot-password reset;
password change/reset security notice and upload-limit alert when an upload is
denied by its hourly limit. Usage
alerts deduplicate per account per UTC clock hour. Usage/document mail respects
notification preferences both when staging and sending. Security mail ignores
that optional preference. Recorded bounces/complaints suppress future sends.

Search logs for `email.staged`, `email.queued`, `email.attempt`,
`email.provider_accepted`, `email.retry`, `email.failed`, `email.webhook`,
`email.enqueue_failed`, and `email.outbox_error`. Correlate using `job`, the
outbox primary key. Logs omit recipients, bodies, reset links, and credentials.
Outbox template context is cleared on terminal status; recipient/subject and
status metadata remain for audit. Redis terminal records expire after 48 hours.

Read-only operational queries:

```sql
SELECT status, count(*) FROM email_outbox GROUP BY status;
SELECT id, template, status, attempts, provider_id, last_error,
       created_at, updated_at, next_attempt_at, accepted_at, delivered_at
FROM email_outbox ORDER BY created_at DESC LIMIT 100;
```

For a production smoke test, use an account you control: signup, request/reset
its password, change its password, process a document, and exceed its configured
upload limit. Confirm outbox transitions, Resend events, and receipt. Never use
production user accounts for automated tests.
