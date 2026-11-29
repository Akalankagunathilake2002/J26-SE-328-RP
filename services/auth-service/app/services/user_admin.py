import uuid

from app.core.security import hash_password
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService


class UserNotFoundError(Exception):
    pass


class ForbiddenChangeError(Exception):
    """A change that would lock admins out: changing your own role, deleting yourself, removing the last admin."""


class UserAdminService:
    """User management for admins: list, create, change role or name, reset password, delete."""

    def __init__(self, repository: UserRepository, auth: AuthService) -> None:
        self.repository = repository
        self.auth = auth

    async def list(self, query: str | None, role: str | None, limit: int, offset: int):
        users, total = await self.repository.search(query.strip() if query else None, role, limit, offset)
        return users, total, await self.repository.count_by_role()

    async def create(self, full_name: str, email: str, password: str, role: str) -> User:
        # Registers like the sign-up form (duplicate emails are refused the same way), then sets the role
        user = await self.auth.register(full_name, email, password)
        if role != user.role:
            user.role = role
            user = await self.repository.save(user)
        return user

    async def _get(self, user_id: uuid.UUID) -> User:
        user = await self.repository.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(user_id)
        return user

    async def _keeps_an_admin(self, user: User) -> None:
        if user.role == "admin" and (await self.repository.count_by_role()).get("admin", 0) <= 1:
            raise ForbiddenChangeError("Skillaro needs at least one admin. Make someone else an admin first.")

    async def update(self, actor: User, user_id: uuid.UUID, full_name: str | None, role: str | None) -> User:
        user = await self._get(user_id)
        if role is not None and role != user.role:
            if user.id == actor.id:
                raise ForbiddenChangeError("You can't change your own role. Ask another admin.")
            await self._keeps_an_admin(user)
            user.role = role
        if full_name is not None:
            user.full_name = full_name.strip()
        return await self.repository.save(user)

    async def reset_password(self, user_id: uuid.UUID, password: str) -> User:
        user = await self._get(user_id)
        user.password_hash = hash_password(password)
        return await self.repository.save(user)

    async def delete(self, actor: User, user_id: uuid.UUID) -> None:
        user = await self._get(user_id)
        if user.id == actor.id:
            raise ForbiddenChangeError("You can't delete your own account here.")
        await self._keeps_an_admin(user)
        await self.repository.delete(user)
