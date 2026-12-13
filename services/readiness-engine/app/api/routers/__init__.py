from app.api.routers.analyses import router as analyses_router
from app.api.routers.diagnostics import router as diagnostics_router
from app.api.routers.health import router as health_router
from app.api.routers.industry_profiles import router as industry_profiles_router
from app.api.routers.settings import router as settings_router

__all__ = [
    "analyses_router",
    "diagnostics_router",
    "health_router",
    "industry_profiles_router",
    "settings_router",
]
