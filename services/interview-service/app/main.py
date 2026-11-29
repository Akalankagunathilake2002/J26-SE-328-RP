from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.database import engine, Base
from app.api.v1.interview_router import router as interview_router
from app.api.v1.invitation_router import router as invitation_router
# Register models
import app.models.interview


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
    print(f"[{settings.SERVICE_NAME}] Starting up. Verifying database tables...")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # create_all doesn't add columns to existing tables
            from sqlalchemy import text
            await conn.execute(text(
                "ALTER TABLE interview_turns ADD COLUMN IF NOT EXISTS reference_answer TEXT, "
                "ADD COLUMN IF NOT EXISTS rubric_criteria JSONB, "
                "ADD COLUMN IF NOT EXISTS phase VARCHAR(20) NOT NULL DEFAULT 'core', "
                "ADD COLUMN IF NOT EXISTS follow_up_of UUID REFERENCES interview_turns(id) ON DELETE SET NULL"
            ))
            await conn.execute(text(
                "ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS candidate_name VARCHAR(100), "
                "ADD COLUMN IF NOT EXISTS duration_minutes INTEGER, "
                "ADD COLUMN IF NOT EXISTS candidate_intro TEXT"
            ))
            await migrate_student_ids_to_uuid(conn, ["interview_sessions"], settings.SERVICE_NAME)
            await conn.execute(text(
                "ALTER TABLE interview_invitations ADD COLUMN IF NOT EXISTS recording_file_id VARCHAR(200), "
                "ADD COLUMN IF NOT EXISTS recording_mime VARCHAR(100), "
                "ADD COLUMN IF NOT EXISTS recording_bytes INTEGER, "
                "ADD COLUMN IF NOT EXISTS recording_seconds INTEGER, "
                "ADD COLUMN IF NOT EXISTS recording_uploaded_at TIMESTAMPTZ"
            ))
        print(f"[{settings.SERVICE_NAME}] Database tables verified successfully.")

        # Auto-seed question rubrics if table has fewer than 20 items
        try:
            from sqlalchemy import func, select
            from app.models.interview import InterviewDocument
            from ingestion.ingest_rubrics import run_interview_ingestion, load_question_bank
            from app.core.database import AsyncSessionLocal
            async with AsyncSessionLocal() as session:
                res = await session.execute(select(func.count(InterviewDocument.id)))
                count = res.scalar() or 0
                on_disk = len(load_question_bank())
                if count < on_disk:
                    print(f"[{settings.SERVICE_NAME}] Seeding interview question bank ({count} in database, {on_disk} on disk)...")
                    await run_interview_ingestion()
        except Exception as e:
            print(f"[{settings.SERVICE_NAME}] Auto-ingestion notice: {e}")
    except Exception as e:
        print(f"[{settings.SERVICE_NAME}] Database connection warning: {e}")

    yield

    print(f"[{settings.SERVICE_NAME}] Shutting down database engine...")
    await engine.dispose()


app = FastAPI(
    title="AI Mock Interview Assistant Microservice",
    description="Speech-enabled mock interview and RAG evaluation service",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": settings.SERVICE_NAME,
        "environment": settings.ENVIRONMENT
    }

app.include_router(invitation_router, prefix="/api/v1")
app.include_router(interview_router, prefix="/api/v1")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)

