from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_settings import SystemSetting


class SystemSettingsRepository:
    """Data-access layer for persistent SSKS system settings."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_all(self) -> list[SystemSetting]:
        result = await self.session.execute(
            select(SystemSetting).order_by(SystemSetting.category, SystemSetting.setting_key)
        )
        return list(result.scalars().all())

    async def get_by_key(self, setting_key: str) -> SystemSetting | None:
        result = await self.session.execute(
            select(SystemSetting).where(SystemSetting.setting_key == setting_key)
        )
        return result.scalar_one_or_none()

    async def create_if_missing(self, setting: SystemSetting) -> SystemSetting:
        existing = await self.get_by_key(setting.setting_key)
        if existing is not None:
            return existing
        self.session.add(setting)
        await self.session.flush()
        return setting
