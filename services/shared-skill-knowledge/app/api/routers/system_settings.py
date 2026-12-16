from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_ssks_settings_service, require_admin
from app.core.security import Principal
from app.schemas.system_settings import (
    SsksSettingUpdateRequest,
    SsksSettingUpdateResponse,
    SsksSettingsListResponse,
)
from app.services.system_settings import (
    InvalidSsksSettingValueError,
    SsksSettingNotFoundError,
    SsksSettingsService,
    SsksSettingsStorageUnavailableError,
)

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SsksSettingsListResponse)
async def list_ssks_settings(
    _admin: Annotated[Principal, Depends(require_admin)],
    service: Annotated[SsksSettingsService, Depends(get_ssks_settings_service)],
) -> SsksSettingsListResponse:
    """List persistent SSKS AI provider and candidate analysis settings (admin only)."""
    try:
        return await service.list_settings()
    except SsksSettingsStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except InvalidSsksSettingValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.put("/{setting_key}", response_model=SsksSettingUpdateResponse)
async def update_ssks_setting(
    setting_key: str,
    payload: SsksSettingUpdateRequest,
    admin: Annotated[Principal, Depends(require_admin)],
    service: Annotated[SsksSettingsService, Depends(get_ssks_settings_service)],
) -> SsksSettingUpdateResponse:
    """Update a persistent SSKS system setting with server-side safety bounds (admin only)."""
    try:
        return await service.update_setting(
            setting_key=setting_key,
            raw_value=payload.value,
            updated_by=str(admin.user_id),
        )
    except SsksSettingNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvalidSsksSettingValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except SsksSettingsStorageUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
