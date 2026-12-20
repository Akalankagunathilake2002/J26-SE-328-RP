"""Improvement plans from C03 readiness analyses (contract agreed with C03).

  POST /learning/improvement-plans                       {analysis_id, selected_skill_ids?} -> the plan
  GET  /learning/improvement-plans?analysis_id=...       the student's plan for an analysis, or null
  GET  /learning/improvement-plans/{plan_id}             the plan with progress

The student comes from their login token (auth service), never from the request. The analysis is fetched from
C03 with the same token, so C03 checks it is theirs, and only C03's own data is stored: a browser can't change
the readiness score or gaps on the way."""
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.integrations.callers import Caller, current_caller, readiness_analysis
from app.services import improvement_plan

router = APIRouter(prefix="/learning/improvement-plans", tags=["Improvement plans (C03 → C04)"])


class PlanRequest(BaseModel):
    analysis_id: uuid.UUID
    # The gaps the student chose in C03; empty means all of the analysis's priority skills
    selected_skill_ids: List[str] = Field(default_factory=list, max_length=improvement_plan.MAX_SKILLS)


@router.post("")
async def start_plan(request: PlanRequest, response: Response, caller: Caller = Depends(current_caller),
                     db: AsyncSession = Depends(get_db)):
    payload = await readiness_analysis(str(request.analysis_id), caller)
    selected = list(dict.fromkeys(s.strip() for s in request.selected_skill_ids if s and s.strip()))
    plan, resumed = await improvement_plan.create_or_resume(db, caller.id, request.analysis_id, payload, selected)
    response.status_code = 200 if resumed else 201
    return {**await improvement_plan.describe(db, plan), "resumed": resumed}


@router.get("")
async def plan_for_analysis(analysis_id: uuid.UUID, caller: Caller = Depends(current_caller),
                            db: AsyncSession = Depends(get_db)) -> Optional[dict]:
    plan = await improvement_plan.find_plan(db, caller.id, analysis_id)
    return await improvement_plan.describe(db, plan) if plan else None


@router.get("/{plan_id}")
async def get_plan(plan_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    return await improvement_plan.describe(db, await improvement_plan.get_plan(db, plan_id, caller.id))
