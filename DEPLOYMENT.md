# Deployment

Frontend runs on Vercel; the FastAPI backend runs on a container host (Hugging Face
Spaces, Cloud Run, or Oracle Cloud Always Free). The browser only ever talks to the
Vercel domain — `/api/*` is rewritten to the backend, which keeps the session cookie
first-party and avoids the missing CORS middleware.

## 1. Point the frontend at your backend

Edit `frontend/vercel.json` and replace the placeholder rewrite destination:

```json
{
  "source": "/api/:path*",
  "destination": "https://your-backend-host/api/:path*"
}
```

Keep the `/api/:path*` suffix so the backend keeps receiving the same paths it
serves locally. This is the only value that needs changing.

## 2. Create the Vercel project

| Setting | Value |
| --- | --- |
| Repository | this repo |
| **Root Directory** | `frontend` |
| Framework Preset | Vite (auto-detected) |
| Install Command | `npm ci` (from `vercel.json`) |
| Build Command | `npm run build` (from `vercel.json`) |
| Output Directory | `dist` (from `vercel.json`) |
| Node.js Version | 20.x or 22.x (`engines` requires ≥20.19 / ≥22.12) |

No environment variables are required — the app uses relative `/api/v1/...` paths.

## 3. Backend prerequisites

The frontend deploy is complete without these, but the app will not work until the
backend is reachable at the URL in step 1 and has the following configured.

**Environment**

```
APP_ENV=production
DATABASE_URL=postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
DATABASE_NULL_POOL=true
CLOUDINARY_CLOUD_NAME=... CLOUDINARY_API_KEY=... CLOUDINARY_API_SECRET=...
REDIS_URL=rediss://...          # or UPSTASH_REDIS_REST_URL + UPSTASH_REDIS_REST_TOKEN
GEMINI_API_KEY=...  GROQ_API_KEY=...
FRONTEND_URL=https://<project>.vercel.app
MAX_UPLOAD_SIZE_MB=4  MAX_PDF_SIZE_MB=4
LOG_TO_FILE=false  LOG_FORMAT=json
```

- `APP_ENV=production` makes startup fail fast if Cloudinary or Redis are unhealthy,
  and switches the session cookie to `__Host-rag_session` (HTTPS only).
- Uploads are capped at 4 MB because Vercel rewrites reject bodies above ~4.5 MB.
  Raise both limits only if you bypass the proxy for uploads.
- Supabase free projects pause after ~7 days of inactivity. Because startup fails
  when the database is unreachable, keep the project warm with a scheduled
  `/health` ping, or raise `DATABASE_CONNECT_TIMEOUT_SECONDS`.

**Migrations** are not applied automatically in production:

```bash
cd backend
APP_ENV=production \
DATABASE_URL='postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require' \
python -m app.db.migrate
```

Use the session-mode pooler (port 5432) for migrations and the transaction-mode
pooler (port 6543) for the app. `001_init.sql` creates the `pgvector` extension; if
you enabled pgvector from the Supabase dashboard instead, make sure the `extensions`
schema is on `search_path` before running migrations.

## 4. Known issue: rate limiting behind the proxy

`backend/app/middleware/rate_limit.py` keys limits on `request.client.host`. Behind
the Vercel rewrite every request arrives from Vercel's edge, so all users share one
bucket (10 logins/min and 50 requests/min total). Fix before opening the app up:
trust `X-Forwarded-For` when a `TRUST_PROXY_HEADERS=true` flag is set.

## 5. Smoke test after deploying

- [ ] `https://<project>.vercel.app/` loads the landing page
- [ ] `/workspace`, `/profile`, `/login` load on a hard refresh (SPA rewrites)
- [ ] `/api/v1/auth/me` returns 401 rather than an HTML page (proxy works)
- [ ] Sign up → `__Host-rag_session` cookie is stored on the Vercel domain
- [ ] Create a notebook, upload a PDF under 4 MB, wait for `ready`
- [ ] Ask a question and confirm citations render
- [ ] Profile page shows the notebook sidebar; theme toggle survives a reload
- [ ] `https://<backend>/health` reports `"database":"ready"` and `"redis":"connected"`

## Rollback

Vercel keeps every deployment — open **Deployments → … → Promote to Production**.
