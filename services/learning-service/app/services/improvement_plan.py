"""Improvement plans: a student turns a C03 readiness analysis into learning in the Edu Assistant.

A plan is a row of student_learning_sessions (analysis_id, analysis_context: C03's payload and the chosen
skills; unique per student and analysis) plus one student_topic_progress row per chosen skill (unique per
student, analysis and skill, so two plans never share progress). Learning itself reuses the
Edu Assistant: each skill is a lesson topic taught in three stages, checked by quizzes recorded in edu_mastery,
with missed questions in edu_review_items. Nothing new is stored for progress; it is read from those tables."""
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.learning import EduMastery, EduReviewItem, StudentLearningSession, StudentTopicProgress
from app.services.edu_assistant import MASTERY_PERCENT

STAGES = ("beginner", "intermediate", "advanced")
MAX_SKILLS = 20
# Fields of each C03 priority skill kept with the plan (others in C03's payload are ignored)
SKILL_FIELDS = ("skillId", "skillName", "priorityRank", "learningPriority", "gap", "gapLevel",
                "currentProficiencyLevel", "requiredProficiencyLevel", "evidenceSource", "confidence")


def plan_skills(payload: Dict[str, Any], selected: Optional[List[str]]) -> List[Dict[str, Any]]:
    """C03's priority skills the plan covers, in C03's priority order. With a selection, exactly those skills,
    which must all be among the analysis's priority skills; otherwise all of them."""
    priority = [s for s in payload.get("prioritySkills") or [] if isinstance(s, dict) and s.get("skillId") and s.get("skillName")]
    priority.sort(key=lambda s: (s.get("priorityRank") is None, s.get("priorityRank") or 0))
    if selected:
        known = {str(s["skillId"]) for s in priority}
        unknown = [sid for sid in selected if sid not in known]
        if unknown:
            raise HTTPException(status_code=422, detail=f"These skills aren't gaps in this analysis: {', '.join(unknown[:5])}")
        chosen = set(selected)
        priority = [s for s in priority if str(s["skillId"]) in chosen]
    if not priority:
        raise HTTPException(status_code=422, detail="This analysis has no skill gaps to learn.")
    return [{k: s.get(k) for k in SKILL_FIELDS if k in s} for s in priority[:MAX_SKILLS]]


async def create_or_resume(db: AsyncSession, student_id: str, analysis_id: uuid.UUID, payload: Dict[str, Any],
                           selected: Optional[List[str]]) -> tuple:
    """The student's plan for this analysis: created the first time, updated (selection, C03 snapshot) after."""
    if str(payload.get("user_id") or "") != student_id:
        # C03 lets admins read any analysis; a plan is only ever the analysed student's own
        raise HTTPException(status_code=404, detail="That readiness analysis wasn't found.")
    skills = plan_skills(payload, selected)
    role = (payload.get("roleName") or "Career").strip()[:100]
    context = {
        "source": "C03",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "selected_skill_ids": [s["skillId"] for s in skills],
        "skills": skills,
        "analysis": {k: payload.get(k) for k in (
            "analysisId", "analysisType", "vacancyId", "roleId", "roleName", "careerLevel", "readinessScore",
            "baselineReadinessScore", "profileVersionId", "scoringConfigVersion") if k in payload},
    }
    title = f"Improvement plan: {role}"[:255]

    # The plan row: inserted unless the student already has one for this analysis. The unique index
    # (uq_learning_session_plan) makes this atomic, so two requests at once still give one plan.
    new_id = (await db.execute(
        insert(StudentLearningSession)
        .values(id=uuid.uuid4(), student_id=student_id, analysis_id=analysis_id, target_role=role,
                session_title=title, analysis_context=context, created_at=datetime.now(timezone.utc))
        .on_conflict_do_nothing(index_elements=["student_id", "analysis_id"],
                                index_where=StudentLearningSession.analysis_id.isnot(None))
        .returning(StudentLearningSession.id))).scalar_one_or_none()
    resumed = new_id is None
    plan = await find_plan(db, student_id, analysis_id)
    if resumed:
        plan.target_role, plan.session_title, plan.analysis_context = role, title, context

    # This plan's own progress row per skill (uq_topic_progress_plan_skill): rows of other plans, and the
    # student's general learning progress, are never touched
    for s in skills:
        topic = str(s["skillName"]).strip()[:100]
        stmt = insert(StudentTopicProgress).values(
            id=uuid.uuid4(), student_id=student_id, analysis_id=analysis_id, skill_id=str(s["skillId"])[:50],
            topic=topic, target_role=role, queries_count=0, status="in_progress",
            last_studied_at=datetime.now(timezone.utc))
        await db.execute(stmt.on_conflict_do_update(
            index_elements=["student_id", "analysis_id", "skill_id"],
            index_where=StudentTopicProgress.analysis_id.isnot(None),
            set_={"topic": stmt.excluded.topic, "target_role": stmt.excluded.target_role}))
    await db.commit()
    await db.refresh(plan)
    return plan, resumed


async def get_plan(db: AsyncSession, plan_id: str, student_id: str) -> StudentLearningSession:
    try:
        plan = await db.get(StudentLearningSession, uuid.UUID(plan_id))
    except ValueError:
        plan = None
    if plan is None or plan.analysis_id is None or str(plan.student_id) != student_id:
        raise HTTPException(status_code=404, detail="No such improvement plan.")
    return plan


async def find_plan(db: AsyncSession, student_id: str, analysis_id: uuid.UUID) -> Optional[StudentLearningSession]:
    return (await db.execute(select(StudentLearningSession).where(
        StudentLearningSession.student_id == student_id, StudentLearningSession.analysis_id == analysis_id)
        .order_by(StudentLearningSession.created_at.desc()).limit(1))).scalar_one_or_none()


async def plan_rows(db: AsyncSession, plan: StudentLearningSession) -> Dict[str, StudentTopicProgress]:
    """This plan's progress rows, by skill id."""
    return {r.skill_id: r for r in (await db.execute(select(StudentTopicProgress).where(
        StudentTopicProgress.student_id == plan.student_id,
        StudentTopicProgress.analysis_id == plan.analysis_id))).scalars()}


async def record_study(db: AsyncSession, plan_id: Optional[str], student_id: str, topic: str) -> None:
    """A lesson studied inside a plan counts toward that plan's row for the skill (and no other plan's)."""
    if not plan_id:
        return
    try:
        plan = await get_plan(db, plan_id, student_id)
    except HTTPException:
        return                       # not this student's plan: nothing is recorded against it
    wanted = topic.strip().lower()
    skill = next((s for s in (plan.analysis_context or {}).get("skills") or []
                  if str(s.get("skillName", "")).strip().lower() == wanted), None)
    if not skill:
        return
    row = (await plan_rows(db, plan)).get(str(skill["skillId"])[:50])
    if row is not None:
        row.queries_count = (row.queries_count or 0) + 1
        row.last_studied_at = datetime.now(timezone.utc)
        await db.commit()


async def describe(db: AsyncSession, plan: StudentLearningSession) -> Dict[str, Any]:
    """The plan with each skill's progress: best quiz result per stage (Edu Assistant mastery records, the
    student's results for that skill wherever they took the quiz), and this plan's own row (lessons studied
    in the plan, last studied, status)."""
    ctx = plan.analysis_context or {}
    skills = ctx.get("skills") or []
    student = str(plan.student_id)
    topics = {str(s["skillName"]).strip().lower() for s in skills}
    best: Dict[tuple, int] = {}
    for r in (await db.execute(select(EduMastery).where(EduMastery.student_id == student,
                                                         func.lower(EduMastery.topic).in_(topics)))).scalars():
        pct = round(100 * r.mcq_correct / r.mcq_total) if r.mcq_total else round(r.open_score or 0)
        key = (r.topic.strip().lower(), r.level)
        best[key] = max(best.get(key, 0), pct)
    due = await db.scalar(select(func.count(EduReviewItem.id)).where(
        EduReviewItem.student_id == student, EduReviewItem.done.is_(False),
        EduReviewItem.due_at <= datetime.now(timezone.utc), func.lower(EduReviewItem.topic).in_(topics))) or 0

    rows = await plan_rows(db, plan)
    out, changed = [], False
    for s in skills:
        name = str(s["skillName"]).strip()
        stages = {st: {"best_percent": best.get((name.lower(), st)),
                       "mastered": (best.get((name.lower(), st)) or 0) >= MASTERY_PERCENT} for st in STAGES}
        done = stages["advanced"]["mastered"]
        next_stage = next((st for st in STAGES if not stages[st]["mastered"]), None)
        row = rows.get(str(s["skillId"])[:50])
        # Keep this plan's row in step (a skill is done once its advanced stage is passed)
        if row is not None and done and row.status != "completed":
            row.status, changed = "completed", True
        out.append({**s, "stages": stages, "completed": done, "next_stage": next_stage,
                    "lessons_studied": row.queries_count if row else 0,
                    # Only once a lesson has been studied in the plan (the row's creation time isn't study)
                    "last_studied_at": row.last_studied_at.isoformat() if row and row.queries_count and row.last_studied_at else None})
    if changed:
        await db.commit()

    analysis = ctx.get("analysis") or {}
    return {
        "plan_id": str(plan.id), "analysis_id": str(plan.analysis_id), "target_role": plan.target_role,
        "analysis_type": analysis.get("analysisType"), "career_level": analysis.get("careerLevel"),
        "readiness_score": analysis.get("readinessScore"), "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "skills": out, "skills_completed": sum(1 for s in out if s["completed"]), "reviews_due": due,
    }
