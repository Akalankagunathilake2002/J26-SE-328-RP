"""How an interview a company scheduled differs from practice: it is a conversation, not coaching.

The candidate never receives scores, feedback, rubrics or a report, from any endpoint. Elena acknowledges each
answer neutrally and moves on, and the answer is scored in the background for the company, whose report
(invitation_router.report) is the only place the results appear."""
import asyncio
import re
import uuid
from typing import List, Optional, Set

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.interview import InterviewInvitation, InterviewTurn
from app.schemas.interview import EvaluateAnswerRequest
from app.services.evaluation_rag import evaluation_rag_service
from app.services.interview_rag import interview_rag_service

CANDIDATE_MESSAGE = "The results of this interview go to the company."
ACKNOWLEDGEMENTS = ("Thank you, I've noted that.", "Okay, thanks for walking me through that.",
                    "Alright, thank you.", "Thanks, that gives me a picture of how you approach it.")
# Words that tell the candidate how they did. A reply containing one is replaced by a neutral one.
_JUDGEMENT = re.compile(
    r"\b(great|good|excellent|perfect|impressive|strong|solid|fantastic|wonderful|amazing|nice|well done|insightful|"
    r"correct(ly)?|incorrect|right|wrong|miss(ed|ing)?|lack(ed|ing)?|weak|unfortunately|should have|could have|"
    r"improve(ment)?|score[ds]?|feedback|accurate|inaccurate|thorough|clear(ly)?|"
    r"relevant|suitable|fit|ideal|valuable|useful|helpful|interesting|important|love(ly)?|glad|enough|only|just)\b", re.I)
RETRY_AFTER_S = (0, 5, 20)

_tasks: Set[asyncio.Task] = set()          # asyncio keeps only weak references to tasks
_scoring: Set[uuid.UUID] = set()           # turns being scored now


async def invitation_of(db: AsyncSession, session_id: uuid.UUID) -> Optional[InterviewInvitation]:
    """The company invitation this interview belongs to, or None for a practice interview."""
    return (await db.execute(select(InterviewInvitation).where(InterviewInvitation.session_id == session_id)
                             .limit(1))).scalar_one_or_none()


def neutral(text: Optional[str], index: int = 0) -> str:
    """The reply if it only acknowledges; otherwise a fixed neutral one."""
    text = (text or "").strip()
    if not text or "?" in text or len(text.split()) > 30 or _JUDGEMENT.search(text):
        return ACKNOWLEDGEMENTS[index % len(ACKNOWLEDGEMENTS)]
    return text


async def acknowledge(question: str, answer: str, index: int = 0) -> str:
    prompt = (
        f"You are {settings.INTERVIEWER_NAME}, interviewing a candidate for a job. You asked: {question}\n"
        f"The candidate answered: {answer[:1200]}\n\n"
        "Say ONE short, natural sentence that shows you listened, mentioning something they said, before you move "
        "on. Stay neutral: do not praise, criticise, correct, sum them up, or hint at how the answer was or whether "
        "they suit the job. Don't ask a question. "
        "Plain spoken words, under 18 words.")
    return neutral(await interview_rag_service.complete(prompt, temperature=0.5, max_tokens=60), index)


async def _score(request: EvaluateAnswerRequest) -> None:
    turn_id = uuid.UUID(request.turn_id)
    try:
        for delay in RETRY_AFTER_S:
            await asyncio.sleep(delay)
            try:
                async with AsyncSessionLocal() as db:
                    await evaluation_rag_service.evaluate_spoken_answer(session=db, request=request)
                return
            except Exception as e:
                print(f"[interview-service] Scoring turn {turn_id} failed, will retry: {e}")
    finally:
        _scoring.discard(turn_id)


def score_in_background(request: EvaluateAnswerRequest) -> None:
    turn_id = uuid.UUID(request.turn_id)
    if turn_id in _scoring:
        return
    _scoring.add(turn_id)
    task = asyncio.create_task(_score(request))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def score_unscored(db: AsyncSession, session_id: uuid.UUID, student_id: str) -> int:
    """Answers given but not scored yet (the model was busy or down, or the service restarted): scores them now
    and returns how many, so the company's report can say so."""
    turns: List[InterviewTurn] = list((await db.execute(select(InterviewTurn).where(
        InterviewTurn.session_id == session_id, InterviewTurn.phase == "core",
        InterviewTurn.transcript.isnot(None), InterviewTurn.technical_accuracy_score.is_(None)))).scalars())
    for t in turns:
        score_in_background(EvaluateAnswerRequest(turn_id=str(t.id), transcript=t.transcript, student_id=str(student_id)))
    return len(turns)
