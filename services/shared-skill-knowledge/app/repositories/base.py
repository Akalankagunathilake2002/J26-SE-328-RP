from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


class ConflictError(Exception):
    """Raised when a database write violates a uniqueness or constraint rule."""


async def commit_or_conflict(session: AsyncSession, *objs, refresh_targets=()):
    """Persist pending objects, mapping IntegrityError to ConflictError."""
    for obj in objs:
        session.add(obj)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError from exc
    except Exception:
        await session.rollback()
        raise

    for target in refresh_targets:
        await session.refresh(target)
    return objs[0] if len(objs) == 1 else objs


async def delete_and_commit(session: AsyncSession, obj) -> None:
    """Delete an ORM entity and commit, rolling back on failure."""
    try:
        await session.delete(obj)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError from exc
    except Exception:
        await session.rollback()
        raise


async def _max_prefixed_sequence_num(session: AsyncSession, column, prefix: str) -> int:
    stmt = select(column).where(column.like(f"{prefix}%"))
    result = await session.execute(stmt)
    max_num = 0
    prefix_len = len(prefix)
    for existing_id in result.scalars().all():
        num_part = existing_id[prefix_len:]
        if num_part.isdigit():
            max_num = max(max_num, int(num_part))
    return max_num


async def generate_prefixed_sequence_id(
    session: AsyncSession,
    column,
    prefix: str,
    offset: int = 0,
    *,
    sequence_name: str | None = None,
) -> str:
    """Allocate the next zero-padded canonical ID, advancing lagging PostgreSQL sequences past existing IDs."""
    max_num = await _max_prefixed_sequence_num(session, column, prefix)
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql" and sequence_name and offset == 0:
        seq_exists = (
            await session.execute(
                text("SELECT to_regclass(:seq_name) IS NOT NULL"),
                {"seq_name": sequence_name},
            )
        ).scalar()
        if seq_exists:
            next_val = int(
                (await session.execute(text("SELECT nextval(:seq_name)"), {"seq_name": sequence_name})).scalar_one()
            )
            if next_val <= max_num:
                # Re-sync a lagging sequence without DDL so seeded/imported IDs cannot cause PK collisions.
                target_val = max_num + 1
                await session.execute(
                    text("SELECT setval(:seq_name, :target_val, true)"),
                    {"seq_name": sequence_name, "target_val": target_val},
                )
                return f"{prefix}{target_val:06d}"
            return f"{prefix}{next_val:06d}"

    return f"{prefix}{max_num + 1 + offset:06d}"
