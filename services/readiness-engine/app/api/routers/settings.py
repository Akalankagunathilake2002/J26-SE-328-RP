from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import AdminPrincipal, get_db_session, require_admin_user
from app.schemas.settings import (
    EngineSettingsListResponse,
    EngineSettingUpdateRequest,
    EngineSettingUpdateResponse,
    ScoringConfigSnapshotOut,
)
from app.services.settings_service import (
    InvalidSettingValueError,
    ReadinessSettingsService,
    SettingNotFoundError,
    SettingsStorageUnavailableError,
)

router = APIRouter(prefix="/settings", tags=["settings"])

DbSession = Annotated[AsyncSession, Depends(get_db_session)]
_settings_service = ReadinessSettingsService()


@router.get(
    "",
    response_model=EngineSettingsListResponse,
    summary="List persistent Readiness Engine settings",
)
async def list_engine_settings(
    session: DbSession,
    _admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
) -> Any:
    try:
        config_version, items = await _settings_service.list_settings(session)
        return EngineSettingsListResponse(
            active_config_version=config_version,
            settings=items,
        )
    except SettingsStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except InvalidSettingValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Persisted configuration validation failed: {exc}",
        ) from exc


@router.get(
    "/snapshots",
    response_model=list[ScoringConfigSnapshotOut],
    summary="List immutable scoring configuration snapshots",
)
async def list_config_snapshots(
    session: DbSession,
    _admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
) -> Any:
    try:
        return await _settings_service.list_snapshots(session)
    except SettingsStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.get(
    "/snapshots/{config_version}",
    response_model=ScoringConfigSnapshotOut,
    summary="Get one immutable scoring configuration snapshot by version",
)
async def get_config_snapshot(
    config_version: str,
    session: DbSession,
    _admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
) -> Any:
    try:
        snapshot = await _settings_service.get_snapshot_by_version(session, config_version)
        if snapshot is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Scoring configuration snapshot '{config_version}' is not recorded.",
            )
        return snapshot
    except SettingsStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


@router.put(
    "/{setting_key}",
    response_model=EngineSettingUpdateResponse,
    summary="Update a persistent Readiness Engine setting",
)
async def update_engine_setting(
    setting_key: str,
    body: EngineSettingUpdateRequest,
    session: DbSession,
    admin: Annotated[AdminPrincipal, Depends(require_admin_user)],
) -> Any:
    actor = admin.email or str(admin.user_id)
    try:
        config_version, updated = await _settings_service.update_setting(
            session,
            setting_key=setting_key,
            raw_value=body.value,
            updated_by=actor,
        )
        return EngineSettingUpdateResponse(
            active_config_version=config_version,
            setting=updated,
        )
    except SettingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidSettingValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except SettingsStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
