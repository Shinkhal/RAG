from fastapi import APIRouter

from app.api import auth, email_webhooks
from app.api.routes import admin, admin_auth, bulk, ingest, persona, profile, query, sessions

api_router = APIRouter()

api_router.include_router(ingest.router, prefix="/rag", tags=["ingest"])
api_router.include_router(query.router, prefix="/rag", tags=["query"])
api_router.include_router(bulk.router, prefix="/rag", tags=["bulk"])
api_router.include_router(persona.router, prefix="/rag", tags=["persona"])
api_router.include_router(sessions.router, prefix="/rag", tags=["sessions"])

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(profile.router, prefix="/auth", tags=["profile"])
api_router.include_router(admin_auth.router, prefix="/admin/auth", tags=["admin-auth"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])

api_router.include_router(email_webhooks.router, prefix="/webhooks", tags=["webhooks"])
