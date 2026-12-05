from fastapi import APIRouter

from app.api.routes.agent import router as agent_router
from app.api.routes.auth import router as auth_router
from app.api.routes.blockchain import router as blockchain_router
from app.api.routes.health import router as health_router
from app.api.routes.system import router as system_router
from app.api.routes.transactions import router as tx_router

api_router = APIRouter()

# Primary health & blockchain read endpoints: /api/health, /api/blockchain/*
api_router.include_router(health_router, prefix="/api")
api_router.include_router(blockchain_router, prefix="/api")

# Versioned API endpoints (/api/v1/*)
api_router.include_router(health_router, prefix="/api/v1")
api_router.include_router(blockchain_router, prefix="/api/v1")
api_router.include_router(auth_router, prefix="/api/v1")
api_router.include_router(agent_router, prefix="/api/v1")
api_router.include_router(tx_router, prefix="/api/v1")
api_router.include_router(system_router, prefix="/api/v1")
