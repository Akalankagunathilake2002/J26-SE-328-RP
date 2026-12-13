import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Text, Integer, Numeric, DateTime, ForeignKey, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from pgvector.sqlalchemy import Vector
from app.core.database import Base

# The shared Neon database (infrastructure/neon/setup.sql) stores student ids as uuid, the ids the auth
# service issues. UUID(as_uuid=False) keeps them as strings in Python, so the API is unchanged.
StudentId = UUID(as_uuid=False)


def utc_now() -> datetime:
    """With its timezone: a naive time is read as the server's local time, so anywhere but UTC it was stored
    hours off, and the interview's time budget with it."""
    return datetime.now(timezone.utc)
from app.core.config import settings


class InterviewDocument(Base):
    __tablename__ = "interview_documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String(255), nullable=False)
    role = Column(String(100), nullable=False, index=True)
    topic = Column(String(100), nullable=False)
    difficulty = Column(String(50), nullable=False)  # Entry Level, Mid, Senior
    source = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        Index("idx_interview_docs_role_diff", "role", "difficulty"),
    )


class InterviewChunk(Base):
    __tablename__ = "interview_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("interview_documents.id", ondelete="CASCADE"), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    expected_answer = Column(Text, nullable=True)
    rubric = Column(JSONB, nullable=False, default=dict)
    chunk_metadata = Column("metadata", JSONB, nullable=False, default=dict)
    embedding = Column(Vector(settings.EMBEDDING_DIMENSION), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)

    __table_args__ = (
        Index(
            "idx_interview_chunks_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"}
        ),
    )


class InterviewSession(Base):
    __tablename__ = "interview_sessions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    student_id = Column(StudentId, nullable=False, index=True)
    target_role = Column(String(100), nullable=False)
    experience_level = Column(String(50), nullable=False)
    status = Column(String(50), default="active")
    candidate_name = Column(String(100), nullable=True)
    duration_minutes = Column(Integer, nullable=True)        # planned length, chosen at setup
    # What the candidate said in the introductions, used to personalise the role questions
    candidate_intro = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class InterviewTurn(Base):
    __tablename__ = "interview_turns"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id = Column(UUID(as_uuid=True), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False)
    # "intro" (welcome and getting to know the candidate), "core" (scored role questions) or "closing"
    phase = Column(String(20), nullable=False, default="core")
    question = Column(Text, nullable=False)
    topic = Column(String(100), nullable=False)
    difficulty = Column(String(50), nullable=False)
    transcript = Column(Text, nullable=True)
    # From the question-bank item the question was generated from; the evaluator grades against them
    reference_answer = Column(Text, nullable=True)
    rubric_criteria = Column(JSONB, nullable=True)
    # Set on a follow-up question: the role question whose answer it probes (interview_flow.follow_up)
    follow_up_of = Column(UUID(as_uuid=True), ForeignKey("interview_turns.id", ondelete="SET NULL"), nullable=True)
    technical_accuracy_score = Column(Numeric(3, 2), nullable=True)
    relevance_score = Column(Numeric(3, 2), nullable=True)
    explanation_quality_score = Column(Numeric(3, 2), nullable=True)
    clarity_score = Column(Numeric(3, 2), nullable=True)
    technical_feedback = Column(Text, nullable=True)
    communication_feedback = Column(Text, nullable=True)
    missing_concepts = Column(JSONB, nullable=True)
    strengths = Column(JSONB, nullable=True)
    areas_for_improvement = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class InterviewExperimentLog(Base):
    __tablename__ = "interview_experiment_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    turn_id = Column(UUID(as_uuid=True), ForeignKey("interview_turns.id", ondelete="CASCADE"), nullable=True)
    stt_latency_ms = Column(Numeric(10, 2), nullable=True)
    retrieval_latency_ms = Column(Numeric(10, 2), nullable=True)
    evaluation_latency_ms = Column(Numeric(10, 2), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class InterviewInvitation(Base):
    """A company invites an applicant to a scheduled Skillaro AI interview, with a Google Meet link for any
    live follow-up. The application lives in C01 (job_market); its ids are kept here as values."""
    __tablename__ = "interview_invitations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    company_user_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    company_name = Column(String(200), nullable=False)
    company_email = Column(String(254), nullable=True)
    candidate_student_id = Column(StudentId, nullable=False, index=True)
    candidate_name = Column(String(120), nullable=False)
    candidate_email = Column(String(254), nullable=False)
    job_title = Column(String(200), nullable=False)
    target_role = Column(String(100), nullable=False)
    experience_level = Column(String(50), nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    note = Column(Text, nullable=True)
    meet_link = Column(Text, nullable=True)
    calendar_event_id = Column(String(200), nullable=True)
    status = Column(String(20), nullable=False, default="scheduled")   # scheduled, cancelled
    session_id = Column(UUID(as_uuid=True), ForeignKey("interview_sessions.id", ondelete="SET NULL"), nullable=True)
    # The interview recording, in the Skillaro Google account's Drive; only the company can watch it
    recording_file_id = Column(String(200), nullable=True)
    recording_mime = Column(String(100), nullable=True)
    recording_bytes = Column(Integer, nullable=True)
    recording_seconds = Column(Integer, nullable=True)
    recording_uploaded_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
