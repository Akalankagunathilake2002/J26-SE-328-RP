import logging
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import (
    AuthenticatedUser,
    ensure_profile_ownership,
    require_authenticated_user,
)
from app.profile.proficiency_store import (
    ProficiencyStore,
    StructuredProfileNotFoundError,
    UnknownSkillIdsError,
    default_proficiency_store,
)
from app.schemas.proficiency import (
    LatestProficiencyResponse,
    ProficiencyUpdateRequest,
    ProficiencyUpdateResponse,
)

router = APIRouter(tags=["proficiency"])
logger = logging.getLogger(__name__)


@router.get(
    "/users/{user_id}/proficiency",
    response_model=LatestProficiencyResponse,
    summary="Retrieve the latest structured student profile proficiencies",
)
async def get_user_proficiency(
    user_id: uuid.UUID,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    store: Annotated[ProficiencyStore, Depends(default_proficiency_store)],
) -> LatestProficiencyResponse:
    ensure_profile_ownership(user_id, current_user)
    try:
        return await store.get_latest_proficiency(user_id)
    except StructuredProfileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (SQLAlchemyError, OSError) as exc:
        logger.exception("Database error while loading proficiency for %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Student profile storage is temporarily unavailable.",
        ) from exc


@router.put(
    "/users/{user_id}/proficiency",
    response_model=ProficiencyUpdateResponse,
    summary="Update student skill proficiency and create a new immutable profile version",
)
async def update_user_proficiency(
    user_id: uuid.UUID,
    payload: ProficiencyUpdateRequest,
    current_user: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    store: Annotated[ProficiencyStore, Depends(default_proficiency_store)],
) -> ProficiencyUpdateResponse:
    ensure_profile_ownership(user_id, current_user)
    try:
        return await store.update_proficiency(user_id, payload.skills)
    except StructuredProfileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except UnknownSkillIdsError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (SQLAlchemyError, OSError) as exc:
        logger.exception("Database error while updating proficiency for %s", user_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Student profile storage is temporarily unavailable.",
        ) from exc
