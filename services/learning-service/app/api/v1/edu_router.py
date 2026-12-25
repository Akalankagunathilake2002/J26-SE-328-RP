import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, get_db
from app.integrations.callers import Caller, current_caller, own_student
from app.schemas.learning import (
    EduChatRequest, EduChatResponse, GradeAnswerRequest, GradeAnswerResponse, LessonRequest, LessonResponse,
    MasteryRecordRequest, MasteryResponse, QuizRequest, QuizResponse, ReviewAnswerRequest, ReviewAnswerResponse,
    ReviewItem,
)
from app.services import edu_assistant, improvement_plan
from app.services.learning_rag import LLMUnavailable
from app.services.progress_service import progress_service

router = APIRouter(prefix="/learning/edu", tags=["Skillaro Edu Assistant"])

# Every endpoint acts for the logged-in student (their token, checked with the auth service): a student id in
# the body is replaced, and one in the path must be the caller's own (admins may read anyone's).


def _as_caller(request, caller: Caller):
    request.student_id = caller.id
    return request


async def _record(db: AsyncSession, student_id: str, role: str, question: str, answer: str, topic: str):
    # Progress is a side effect: a failure here must not lose the student's answer
    try:
        await progress_service.record_query_progress(session=db, student_id=student_id, target_role=role,
                                                     question=question, answer=answer, topic=topic[:100])
    except Exception as e:
        await db.rollback()
        print(f"[Warning] Learning progress not recorded: {e}")


@router.post("/chat", response_model=EduChatResponse)
async def edu_chat(request: EduChatRequest, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """A friendly, multi-turn chat with Skillaro, grounded in the curriculum; suggests topics to learn."""
    request = _as_caller(request, caller)
    response = await edu_assistant.chat(db, request)
    topic = request.current_topic or (response.sources[0].topic if response.sources else "General")
    await _record(db, request.student_id, request.target_role, request.message, response.reply, topic or "General")
    return response


@router.post("/chat/stream")
async def edu_chat_stream(request: EduChatRequest, caller: Caller = Depends(current_caller)):
    """The chat reply streamed as it's written (server-sent events): "delta" events with text, then a
    "done" event with the full reply, sources and suggested topics."""
    request = _as_caller(request, caller)
    async def events():
        # Its own session: the request's one can close before a streamed response finishes
        async with AsyncSessionLocal() as db:
            done = None
            try:
                async for event in edu_assistant.chat_stream(db, request):
                    if event["type"] == "done":
                        done = event
                    yield f"data: {json.dumps(event)}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'detail': str(e)})}\n\n"
                return
            if done:
                topic = request.current_topic or (done["sources"][0].get("topic") if done["sources"] else None)
                await _record(db, request.student_id, request.target_role, request.message, done["reply"],
                              topic or "General")

    # X-Accel-Buffering: nginx (the local gateway) passes each event on instead of buffering the response
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/lesson", response_model=LessonResponse)
async def edu_lesson(request: LessonRequest, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """A lesson on a topic at one stage (beginner / intermediate / advanced), each mapped to two levels of
    Bloom's taxonomy. With plan_id (the student's own plan), it counts toward that plan's progress."""
    request = _as_caller(request, caller)
    try:
        response = await edu_assistant.lesson(db, request)
    except LLMUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    if not response.cached:
        await _record(db, request.student_id, request.target_role, f"Lesson: {request.topic} ({request.level})",
                      response.introduction, request.topic)
    try:
        await improvement_plan.record_study(db, request.plan_id, caller.id, request.topic)
    except Exception as e:
        await db.rollback()
        print(f"[Warning] Plan progress not recorded: {e}")
    return response


@router.post("/quiz", response_model=QuizResponse)
async def edu_quiz(request: QuizRequest, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """MCQs and open questions at the stage's Bloom levels. MCQ answers are included for instant marking."""
    request = _as_caller(request, caller)
    try:
        return await edu_assistant.quiz(db, request)
    except LLMUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))


@router.post("/grade", response_model=GradeAnswerResponse)
async def edu_grade(request: GradeAnswerRequest, caller: Caller = Depends(current_caller)):
    """Marks a written (open) answer with feedback and a model answer."""
    request = _as_caller(request, caller)
    try:
        return await edu_assistant.grade_answer(request)
    except LLMUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))



@router.post("/mastery", response_model=MasteryResponse)
async def record_mastery(request: MasteryRecordRequest, caller: Caller = Depends(current_caller),
                         db: AsyncSession = Depends(get_db)):
    """Saves a finished check (MCQ score, written-answer mark) and schedules missed questions for review."""
    return await edu_assistant.record_mastery(db, _as_caller(request, caller))


@router.get("/mastery/{student_id}", response_model=MasteryResponse)
async def get_mastery(student_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """Best result per topic and stage (the skill tree), and the number of review questions due."""
    return await edu_assistant.mastery(db, own_student(student_id, caller))


@router.get("/reviews/{student_id}", response_model=List[ReviewItem])
async def get_due_reviews(student_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """Missed questions that are due for spaced-repetition review now."""
    return await edu_assistant.due_reviews(db, own_student(student_id, caller))


@router.post("/reviews/{review_id}/answer", response_model=ReviewAnswerResponse)
async def answer_review(review_id: str, request: ReviewAnswerRequest, caller: Caller = Depends(current_caller),
                        db: AsyncSession = Depends(get_db)):
    """Moves one of the student's review questions to its next interval (right) or back to the first (wrong)."""
    result = await edu_assistant.answer_review(db, review_id, request.correct, caller.id)
    if not result:
        raise HTTPException(status_code=404, detail="Unknown review question")
    return result
