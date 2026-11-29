import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    """Persistence for user accounts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        return await self.session.scalar(select(User).where(User.email == email))

    async def add(self, user: User) -> User:
        self.session.add(user)
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def search(self, query: str | None, role: str | None, limit: int, offset: int) -> tuple[list[User], int]:
        """Accounts matching a name or email search and a role, newest first, and how many match in all."""
        conditions = []
        if query:
            pattern = f"%{query.lower()}%"
            conditions.append(or_(func.lower(User.full_name).like(pattern), User.email.like(pattern)))
        if role:
            conditions.append(User.role == role)
        total = await self.session.scalar(select(func.count()).select_from(User).where(*conditions)) or 0
        rows = await self.session.scalars(
            select(User).where(*conditions).order_by(User.created_at.desc(), User.email).limit(limit).offset(offset)
        )
        return list(rows), total

    async def count_by_role(self) -> dict[str, int]:
        rows = await self.session.execute(select(User.role, func.count()).group_by(User.role))
        return {role: count for role, count in rows.all()}

    async def save(self, user: User) -> User:
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def delete(self, user: User) -> None:
        await self.session.delete(user)
        await self.session.commit()
