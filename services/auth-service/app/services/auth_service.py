import uuid

from sqlalchemy.exc import IntegrityError

from app.config.settings import Settings
from app.core.security import (
    create_access_token,
    create_password_reset_token,
    hash_password,
    read_access_token,
    read_password_reset_token,
    reset_token_matches,
    verify_password,
)
from app.models.user import User
from app.repositories.user_repository import UserRepository


class EmailAlreadyRegisteredError(Exception):
    pass


class WrongPasswordError(Exception):
    pass


class InvalidResetLinkError(Exception):
    pass


# Role of each kind of account a person can register. Admins are made by hand.
ROLES = {"student": "user", "company": "hr"}


class AuthService:
    """Registers users, checks credentials and issues access tokens."""

    def __init__(self, repository: UserRepository, settings: Settings) -> None:
        self.repository = repository
        self.settings = settings

    async def register(self, full_name: str, email: str, password: str, account_type: str = "student") -> User:
        email = email.lower()
        if await self.repository.get_by_email(email) is not None:
            raise EmailAlreadyRegisteredError(email)
        user = User(full_name=full_name, email=email, password_hash=hash_password(password), role=ROLES[account_type])
        try:
            return await self.repository.add(user)
        except IntegrityError as exc:  # registered concurrently
            raise EmailAlreadyRegisteredError(email) from exc

    async def authenticate(self, email: str, password: str) -> User | None:
        user = await self.repository.get_by_email(email.lower())
        if not verify_password(password, user.password_hash if user else None):
            return None
        return user

    def issue_token(self, user: User) -> str:
        return create_access_token(user.id, self.settings)

    async def user_from_token(self, token: str) -> User | None:
        user_id: uuid.UUID | None = read_access_token(token, self.settings)
        return await self.repository.get_by_id(user_id) if user_id else None

    async def update_profile(self, user: User, full_name: str | None, email: str | None,
                             current_password: str | None) -> User:
        """Your own name and email. A new email needs the current password (it is the login)."""
        if email is not None and email.lower() != user.email:
            if not verify_password(current_password or "", user.password_hash):
                raise WrongPasswordError()
            email = email.lower()
            if await self.repository.get_by_email(email) is not None:
                raise EmailAlreadyRegisteredError(email)
            user.email = email
        if full_name is not None:
            user.full_name = full_name
        try:
            return await self.repository.save(user)
        except IntegrityError as exc:  # the email was taken concurrently
            raise EmailAlreadyRegisteredError(email) from exc

    async def change_password(self, user: User, current_password: str, new_password: str) -> None:
        if not verify_password(current_password, user.password_hash):
            raise WrongPasswordError()
        user.password_hash = hash_password(new_password)
        await self.repository.save(user)

    async def password_reset_link(self, email: str) -> tuple[User, str] | None:
        """The account and its reset link, or None for an unknown email (the caller answers the same way)."""
        user = await self.repository.get_by_email(email.lower())
        if user is None:
            return None
        token = create_password_reset_token(user.id, user.password_hash, self.settings)
        return user, f"{self.settings.app_url.rstrip('/')}/reset-password?token={token}"

    async def reset_password_with_token(self, token: str, new_password: str) -> User:
        """Sets a new password from an emailed link. A link works once: changing the password invalidates it."""
        claims = read_password_reset_token(token, self.settings)
        user = await self.repository.get_by_id(claims[0]) if claims else None
        if user is None or not reset_token_matches(user.password_hash, claims[1]):
            raise InvalidResetLinkError()
        user.password_hash = hash_password(new_password)
        return await self.repository.save(user)
