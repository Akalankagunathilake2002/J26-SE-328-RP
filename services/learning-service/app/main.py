import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.database import engine, Base
from app.api.v1 import api_v1_router
# Import models to ensure they register on Base.metadata
import app.models.learning


async def _drop_corpus_if_dimension_changed(conn):
    """The curriculum tables are built from data/ at startup, so when EMBEDDING_DIMENSION changes
    (e.g. Gemini 1536 -> local bge-small 384) they are dropped and re-ingested with the new model.
    Student history tables are left alone."""
    from sqlalchemy import text
    current = (await conn.execute(text(
        "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
        "WHERE attrelid = to_regclass('learning_chunks') AND attname = 'embedding'"
    ))).scalar()
    # Only a fixed, different size means another model: "vector" without a size (the shared Neon schema's
    # setup.sql) holds the current vectors and must never trigger a rebuild
    if current and current.startswith("vector(") and current != f"vector({settings.EMBEDDING_DIMENSION})":
        print(f"[{settings.SERVICE_NAME}] Embedding column is {current}, settings want "
              f"vector({settings.EMBEDDING_DIMENSION}): rebuilding the curriculum corpus...")
        await conn.execute(text("DROP TABLE learning_chunks"))
        await conn.execute(text("DROP TABLE IF EXISTS learning_documents"))


def sql_statements(path):
    """The statements of a SQL file, one by one (asyncpg runs one per call); $$ blocks are kept whole."""
    out, current, quoted = [], [], False
    for line in open(path).read().splitlines():
        if not current and (not line.strip() or line.lstrip().startswith("--")):
            continue
        current.append(line)
        quoted ^= line.count("$$") % 2 == 1
        if not quoted and line.rstrip().endswith(";"):
            out.append("\n".join(current))
            current = []
    return out


async def migrate_student_ids_to_uuid(conn, tables, service_name):
    """Older databases (the local Docker one) store student ids as text; the models now use uuid like the
    shared Neon database. Converts a table's column only when every stored id is a valid uuid, so nothing
    is lost; otherwise leaves it and says which table needs attention."""
    from sqlalchemy import text
    for table in tables:
        kind = (await conn.execute(text(
            "SELECT data_type FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND table_name = :t AND column_name = 'student_id'"), {"t": table})).scalar()
        if not kind or kind == "uuid":
            continue
        bad = (await conn.execute(text(
            f"SELECT count(*) FROM {table} WHERE student_id::text !~* "
            "'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'"))).scalar()
        if bad:
            print(f"[{service_name}] {table}.student_id has {bad} non-uuid value(s); left as {kind}. "
                  "Fix or delete those rows, then restart.")
            continue
        await conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN student_id TYPE uuid USING student_id::uuid"))
        print(f"[{service_name}] {table}.student_id converted to uuid")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure tables exist in learning_db
    print(f"[{settings.SERVICE_NAME}] Starting up. Verifying database tables...")
    try:
        async with engine.begin() as conn:
            await _drop_corpus_if_dimension_changed(conn)
            await conn.run_sync(Base.metadata.create_all)
            await migrate_student_ids_to_uuid(conn, ["student_learning_sessions", "student_learning_queries",
                                                     "student_topic_progress", "edu_mastery", "edu_review_items"],
                                              settings.SERVICE_NAME)
            # Columns the shared Neon schema (v2) has; older databases get them here
            from sqlalchemy import text
            await conn.execute(text("ALTER TABLE student_learning_sessions ADD COLUMN IF NOT EXISTS analysis_id UUID, "
                                    "ADD COLUMN IF NOT EXISTS analysis_context JSONB"))
            await conn.execute(text("ALTER TABLE student_topic_progress ADD COLUMN IF NOT EXISTS analysis_id UUID, "
                                    "ADD COLUMN IF NOT EXISTS skill_id VARCHAR(50)"))
            # Improvement plan keys (one plan per analysis, progress per plan); shared with the Neon migration
            for statement in sql_statements(os.path.join(os.path.dirname(__file__), "core", "plan_keys.sql")):
                await conn.execute(text(statement))
        print(f"[{settings.SERVICE_NAME}] Database tables verified successfully.")

        # Auto-seed educational curriculum documents if corpus is empty or needs update
        try:
            from sqlalchemy import func, select
            from app.models.learning import LearningDocument
            from ingestion.ingest import run_ingestion
            from app.core.database import AsyncSessionLocal
            async with AsyncSessionLocal() as session:
                from ingestion.loader import DocumentLoader
                res = await session.execute(select(func.count(LearningDocument.id)))
                count = res.scalar() or 0
                # Re-ingest when data/ has documents the database doesn't (first start, new corpus)
                on_disk = len(DocumentLoader.load_directory(os.path.join(os.path.dirname(__file__), "..", "data")))
                if count < on_disk:
                    print(f"[{settings.SERVICE_NAME}] Seeding curriculum corpus ({count} in database, "
                          f"{on_disk} on disk) in the background...")
                    # A large corpus takes minutes to embed; the service answers from what's loaded meanwhile
                    app.state.ingestion = asyncio.create_task(run_ingestion(skip_existing=True))
                    app.state.ingestion.add_done_callback(
                        lambda t: t.cancelled() or not t.exception() or
                        print(f"[{settings.SERVICE_NAME}] Background ingestion failed: {t.exception()}"))
        except Exception as e:
            print(f"[{settings.SERVICE_NAME}] Auto-ingestion notice: {e}")
    except Exception as e:
        print(f"[{settings.SERVICE_NAME}] Database connection warning during startup: {e}")

    yield

    # Shutdown: dispose of database connection pool
    print(f"[{settings.SERVICE_NAME}] Shutting down database engine...")
    await engine.dispose()


app = FastAPI(
    title="Personalized Learning Assistant Microservice",
    description="RAG-powered learning assistant for the Academic-to-Industry Skill Bridge Platform",
    version="1.0.0",
    lifespan=lifespan
)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Healthcheck
@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": settings.SERVICE_NAME,
        "environment": settings.ENVIRONMENT
    }

# Mount API V1 routes
app.include_router(api_v1_router, prefix="/api/v1")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)

