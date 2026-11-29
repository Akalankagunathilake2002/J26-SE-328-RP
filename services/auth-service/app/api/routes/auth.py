import time

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, status

from app.api.dependencies import AuthServiceDep, CurrentUserDep, SettingsDep
from app.models.user import User
from app.email import templates
from app.email.mailer import send_email
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ResetPasswordWithTokenRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserResponse,
)
from app.services.auth_service import EmailAlreadyRegisteredError, InvalidResetLinkError, WrongPasswordError

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserResponse)
async def register(request: RegisterRequest, service: AuthServiceDep) -> User:
    try:
        return await service.register(request.full_name, request.email, request.password, request.account_type)
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists"
        ) from None


@router.post("/login")
async def login(request: LoginRequest, service: AuthServiceDep, settings: SettingsDep) -> TokenResponse:
    user = await service.authenticate(request.email, request.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return TokenResponse(
        access_token=service.issue_token(user),
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUserDep) -> User:
    return user


@router.patch("/me", response_model=UserResponse)
async def update_me(request: UpdateProfileRequest, user: CurrentUserDep, service: AuthServiceDep) -> User:
    """Edit your own name and email (the role can only be changed by an admin)."""
    try:
        return await service.update_profile(user, request.full_name, request.email, request.current_password)
    except WrongPasswordError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your current password is incorrect") from None
    except EmailAlreadyRegisteredError:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_my_password(
    request: ChangePasswordRequest, user: CurrentUserDep, service: AuthServiceDep, settings: SettingsDep,
    background: BackgroundTasks,
) -> Response:
    try:
        await service.change_password(user, request.current_password, request.new_password)
    except WrongPasswordError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your current password is incorrect") from None
    background.add_task(send_email, settings, user.email, *templates.password_changed(user.full_name, settings.app_url))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- forgot password (email link)
_FORGOT_COOLDOWN_S = 60
_last_reset_email: dict[str, float] = {}   # per email, so the form can't be used to flood an inbox

FORGOT_REPLY = {"detail": "If an account uses that email, we've sent a link to reset the password."}


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    request: ForgotPasswordRequest, service: AuthServiceDep, settings: SettingsDep, background: BackgroundTasks,
) -> dict:
    """Emails a reset link. Answers the same for unknown emails, so it can't reveal who has an account."""
    email = request.email.lower()
    now = time.monotonic()
    if now - _last_reset_email.get(email, -_FORGOT_COOLDOWN_S) < _FORGOT_COOLDOWN_S:
        return FORGOT_REPLY
    _last_reset_email[email] = now
    found = await service.password_reset_link(email)
    if found:
        user, link = found
        background.add_task(send_email, settings, user.email,
                            *templates.password_reset(user.full_name, link, settings.password_reset_minutes))
    return FORGOT_REPLY


@router.post("/password/reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    request: ResetPasswordWithTokenRequest, service: AuthServiceDep, settings: SettingsDep,
    background: BackgroundTasks,
) -> Response:
    try:
        user = await service.reset_password_with_token(request.token, request.new_password)
    except InvalidResetLinkError:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This reset link has expired or was already used. Ask for a new one.",
        ) from None
    background.add_task(send_email, settings, user.email, *templates.password_changed(user.full_name, settings.app_url))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
