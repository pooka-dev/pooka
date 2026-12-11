"""API v1 router aggregation."""
# ruff: noqa: I001 - Imports structured for Jinja2 template conditionals

from fastapi import APIRouter

from app.api.routes.v1 import health
from app.api.routes.v1 import admin_users, auth, users
from app.api.routes.v1 import admin_ratings
from app.api.routes.v1 import conversations, public_demos
from app.api.routes.v1 import admin_conversations
from app.api.routes.v1 import agent
from app.api.routes.v1 import files
from app.api.routes.v1 import workspace
from app.api.routes.v1 import me_slash_commands
from app.api.routes.v1 import admin_stats

from app.api.routes.v1 import (
    analytics,
    artifacts,
    documents,
    extensions,
    file_pseudonyms,
    monitors,
    pages,
    runtime,
    storage,
    workspaces,
)

v1_router = APIRouter()

v1_router.include_router(health.router, tags=["health"])

v1_router.include_router(auth.router, prefix="/auth", tags=["auth"])
v1_router.include_router(users.router, prefix="/users", tags=["users"])

v1_router.include_router(admin_ratings.router, prefix="/admin/ratings", tags=["admin:ratings"])

v1_router.include_router(conversations.router, prefix="/conversations", tags=["conversations"])
v1_router.include_router(public_demos.router, prefix="/demos", tags=["demos"])

v1_router.include_router(agent.router, tags=["agent"])

v1_router.include_router(files.router, tags=["files"])
v1_router.include_router(workspace.router, prefix="/conversations", tags=["workspace"])

v1_router.include_router(
    admin_conversations.router, prefix="/admin/conversations", tags=["admin-conversations"]
)

v1_router.include_router(admin_users.router, prefix="/admin/users", tags=["admin:users"])
v1_router.include_router(
    me_slash_commands.router, prefix="/me/slash-commands", tags=["me:slash-commands"]
)
v1_router.include_router(admin_stats.router, prefix="/admin", tags=["admin:stats"])

v1_router.include_router(documents.router)
v1_router.include_router(file_pseudonyms.router)

v1_router.include_router(monitors.router)

v1_router.include_router(storage.router)
v1_router.include_router(workspaces.router)
v1_router.include_router(artifacts.router)
v1_router.include_router(extensions.router)

v1_router.include_router(runtime.router)

v1_router.include_router(pages.router)
v1_router.include_router(analytics.router)
