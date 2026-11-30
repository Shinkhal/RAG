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

`backend/Dockerfile` builds a slim production image from
`backend/requirements-prod.txt` (no torch / transformers / boto3). Build context is
`backend/`.

```bash
cd backend
docker build -t rag-api .
docker run --rm -p 8000:8000 --env-file .env rag-api
curl http://127.0.0.1:8000/health
```

The image applies pending migrations on boot, then starts uvicorn on `$PORT`
(default `8000`).

Pick one host:

| Host | Notes |
| --- | --- |
| **Hugging Face Spaces** (Docker, free) | 2 vCPU / 16 GB RAM. Put the contents of `backend/` at the Space repo root, add `README.md` front-matter `sdk: docker` and `app_port: 8000`, set secrets in the Space settings. Free Spaces sleep after ~48 h idle. |
| **Cloud Run** (free tier) | `gcloud run deploy rag-api --source backend --region <region> --memory 2Gi --cpu 1 --allow-unauthenticated --set-env-vars APP_ENV=production` (add the rest of the env vars via `--set-secrets` or the console). The container follows `$PORT`, which Cloud Run injects. Set `--min-instances 1` to keep the in-process ingest worker running. |
| **Oracle Cloud Always Free** | 4 OCPU / 24 GB ARM. Run the container with `docker run -d --restart unless-stopped --env-file .env -p 8000:8000 rag-api` behind Caddy/nginx for TLS. No sleeping. |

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
HTTPS. This takes precedence over SMTP. Keep `SMTP_FROM_EMAIL` set to an
address on your verified Resend domain and `FRONTEND_URL` set to your public
frontend origin for password reset links. Resend uses the same API key as its
SMTP password; configure it in Render secrets, never in source control.

Render Free services block SMTP ports 25, 465, and 587. After deploying, test
a new signup and a password reset and check Resend delivery events and the
recipient inbox. An HTTP 200 reset response deliberately does not disclose
account existence or guarantee email delivery.
