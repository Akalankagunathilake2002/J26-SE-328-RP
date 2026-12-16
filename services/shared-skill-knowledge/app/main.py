import contextlib
import logging
from fastapi import FastAPI, APIRouter, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.core.exceptions import StructuredHTTPException

from app.api.routers import (
    aliases_router,
    candidate_analyses_router,
    candidate_relationships_router,
    candidates_router,
    domains_router,
    embeddings_router,
    normalization_router,
    relationship_analyses_router,
    relationships_router,
    roles_router,
    skill_domains_router,
    skills_router,
    sources_router,
    system_settings_router,
)
from app.api.dependencies import dispose_candidate_analysis_provider
from app.config.settings import get_settings
from app.db.session import dispose_engine, get_sessionmaker
from app.services.embedding_generation import EmbeddingBatchRunner


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup must never execute DDL or alter the shared Neon schema.
    # Safely mark any orphaned QUEUED/RUNNING embedding jobs from a prior process as FAILED.
    try:
        runner = EmbeddingBatchRunner(get_sessionmaker(), settings=get_settings())
        await runner.recover_abandoned_jobs(stale_only=False)
    except Exception:
        # Do not block API startup if DB is unavailable or migration 010 is pending.
        pass
    yield
    dispose_candidate_analysis_provider()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.service_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/ssks/docs",
        redoc_url=None,
        openapi_url="/ssks/openapi.json",
    )

    # Enable CORS for local development and gateway routing.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    ssks_router = APIRouter(prefix="/ssks")

    @ssks_router.get("/health", tags=["health"])
    async def health_check():
        return {"status": "healthy", "service": "shared-skill-knowledge"}

    ssks_router.include_router(domains_router)
    ssks_router.include_router(skills_router)
    ssks_router.include_router(roles_router)
    ssks_router.include_router(normalization_router)
    ssks_router.include_router(candidates_router)
    ssks_router.include_router(candidate_analyses_router)
    ssks_router.include_router(relationships_router)
    ssks_router.include_router(relationship_analyses_router)
    ssks_router.include_router(candidate_relationships_router)
    ssks_router.include_router(skill_domains_router)
    ssks_router.include_router(aliases_router)
    ssks_router.include_router(sources_router)
    ssks_router.include_router(embeddings_router)
    ssks_router.include_router(system_settings_router)

    app.include_router(ssks_router)

    @app.exception_handler(StructuredHTTPException)
    async def structured_http_exception_handler(_request: Request, exc: StructuredHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, **exc.extra},
            headers=exc.headers,
        )

    @app.exception_handler(OperationalError)
    @app.exception_handler(OSError)
    async def db_connectivity_exception_handler(request: Request, exc: Exception):
        logging.getLogger("ssks.db").warning(
            "Database connectivity error on %s %s (%s)",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=503,
            content={"detail": "Database temporarily unavailable. Please retry shortly."},
        )

    return app


app = create_app()
