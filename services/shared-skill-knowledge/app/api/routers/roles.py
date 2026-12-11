from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import (
    get_core_service,
    require_admin,
    require_authenticated_user_or_service,
)
from app.schemas.core import (
    EntityStatus,
    RoleCreate,
    RoleMergeMappingOut,
    RoleOut,
    RoleUpdate,
)
from app.services.core import CoreService

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("/", response_model=list[RoleOut])
@router.get("", response_model=list[RoleOut], include_in_schema=False)
async def list_roles(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: EntityStatus | None = None,
    domain_id: str | None = None,
    search: str | None = None,
    service: CoreService = Depends(get_core_service),
    _=Depends(require_authenticated_user_or_service),
):
    return await service.list_roles(
        limit=limit,
        offset=offset,
        status=status,
        domain_id=domain_id,
        search=search,
    )


@router.get("/merge-mappings", response_model=list[RoleMergeMappingOut])
async def list_role_merge_mappings(
    surviving_role_id: str | None = None,
    limit: int = Query(500, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    service: CoreService = Depends(get_core_service),
    _=Depends(require_authenticated_user_or_service),
):
    return await service.list_role_merge_mappings(
        surviving_role_id=surviving_role_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{role_id}", response_model=RoleOut)
async def get_role(
    role_id: str,
    service: CoreService = Depends(get_core_service),
    _=Depends(require_authenticated_user_or_service),
):
    return await service.get_role(role_id)


@router.post("/", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
@router.post("", response_model=RoleOut, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_role(
    data: RoleCreate,
    service: CoreService = Depends(get_core_service),
    _=Depends(require_admin),
):
    return await service.create_role(data)


@router.patch("/{role_id}", response_model=RoleOut)
async def update_role(
    role_id: str,
    data: RoleUpdate,
    service: CoreService = Depends(get_core_service),
    _=Depends(require_admin),
):
    return await service.update_role(role_id, data)


@router.post("/{role_id}/retire", response_model=RoleOut)
async def retire_role(
    role_id: str,
    service: CoreService = Depends(get_core_service),
    _=Depends(require_admin),
):
    return await service.retire_role(role_id)
