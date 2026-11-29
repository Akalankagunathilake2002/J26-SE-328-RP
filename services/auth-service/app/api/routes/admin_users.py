import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Response, status

from app.api.dependencies import AdminUserDep, SettingsDep, UserAdminServiceDep
from app.email import templates
from app.email.mailer import send_email
from app.models.user import User
from app.schemas.admin import CreateUserRequest, ResetPasswordRequest, Role, UpdateUserRequest, UserListResponse
from app.schemas.auth import UserResponse
from app.services.auth_service import EmailAlreadyRegisteredError
from app.services.user_admin import ForbiddenChangeError, UserNotFoundError

# User management for the admin dashboard. Every route needs an admin's token.
router = APIRouter(prefix="/auth/admin/users", tags=["admin: users"])


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, UserNotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, "No such user")
    if isinstance(exc, ForbiddenChangeError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, EmailAlreadyRegisteredError):
        return HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    raise exc


@router.get("", response_model=UserListResponse)
async def list_users(
    _admin: AdminUserDep,
    service: UserAdminServiceDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    role: Role | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserListResponse:
    users, total, counts = await service.list(q, role, limit, offset)
    return UserListResponse(users=[UserResponse.model_validate(u) for u in users], total=total, counts=counts)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=UserResponse)
async def create_user(request: CreateUserRequest, _admin: AdminUserDep, service: UserAdminServiceDep) -> User:
    try:
        return await service.create(request.full_name, request.email, request.password, request.role)
    except EmailAlreadyRegisteredError as exc:
        raise _errors(exc) from None


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: uuid.UUID, request: UpdateUserRequest, admin: AdminUserDep, service: UserAdminServiceDep
) -> User:
    try:
        return await service.update(admin, user_id, request.full_name, request.role)
    except (UserNotFoundError, ForbiddenChangeError) as exc:
        raise _errors(exc) from None


@router.post("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    user_id: uuid.UUID, request: ResetPasswordRequest, _admin: AdminUserDep, service: UserAdminServiceDep,
    settings: SettingsDep, background: BackgroundTasks,
) -> Response:
    try:
        user = await service.reset_password(user_id, request.password)
    except UserNotFoundError as exc:
        raise _errors(exc) from None
    background.add_task(send_email, settings, user.email, *templates.password_changed(user.full_name, settings.app_url))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: uuid.UUID, admin: AdminUserDep, service: UserAdminServiceDep) -> Response:
    try:
        await service.delete(admin, user_id)
    except (UserNotFoundError, ForbiddenChangeError) as exc:
        raise _errors(exc) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
