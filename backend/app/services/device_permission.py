"""
设备可见性服务

系统内唯一的设备可见性规则，所有查询设备的接口都应通过本服务构造过滤条件：

- 系统管理员（is_system_admin）：可以看到全部设备
- 其他用户：本租户的设备 + 被授权给本租户的分区的设备
- 禁用用户：无权访问任何设备

操作（修改、删除、控制、设参）比查看更严格：跨租户授权只用于查看，
被授权租户只能读其他租户的设备，不能操作；系统管理员不限。
"""
from sqlalchemy import Select, false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models import Device, User
from app.models.models import ZoneTenant


class DevicePermissionService:
    """设备权限服务"""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def authorized_zone_ids(self, user: User) -> list[int]:
        """获取用户租户被授权的分区ID列表"""
        if not user.is_active:
            return []

        result = await self.db.execute(
            select(ZoneTenant.zone_id).where(ZoneTenant.tenant_id == user.tenant_id)
        )
        return [row[0] for row in result.all()]

    async def conditions(self, user: User) -> list[ColumnElement[bool]]:
        """
        返回用于过滤 Device 的 SQL 条件。

        空列表表示不需要过滤（系统管理员）。
        """
        if not user.is_active:
            return [false()]

        if user.is_system_admin:
            return []

        own_tenant = Device.tenant_id == user.tenant_id
        zone_ids = await self.authorized_zone_ids(user)
        if not zone_ids:
            return [own_tenant]

        return [or_(own_tenant, Device.zone_id.in_(zone_ids))]

    async def visible_device_ids_subquery(self, user: User) -> Select:
        """可见设备的 IMEI 子查询，用于告警、时序数据等关联过滤"""
        conditions = await self.conditions(user)
        return select(Device.device_id).where(*conditions)

    async def writable_conditions(self, user: User) -> list[ColumnElement[bool]]:
        """
        返回可操作设备的 SQL 条件（修改、删除、控制、设参）。

        跨租户授权只用于查看：被授权租户不能操作其他租户的设备。
        系统管理员不限；其他用户仅限本租户设备。
        """
        if not user.is_active:
            return [false()]
        if user.is_system_admin:
            return []
        return [Device.tenant_id == user.tenant_id]

    async def can_write_device(self, user: User, device_id: int) -> bool:
        """检查用户是否有权操作指定设备（数据库主键）"""
        conditions = await self.writable_conditions(user)
        result = await self.db.execute(
            select(Device.id).where(Device.id == device_id, *conditions)
        )
        return result.scalar_one_or_none() is not None

    async def get_visible_devices(self, user: User) -> list[Device]:
        """获取用户可见的设备列表"""
        conditions = await self.conditions(user)
        result = await self.db.execute(select(Device).where(*conditions))
        return list(result.scalars().all())

    async def can_access_device(self, user: User, device_id: int) -> bool:
        """
        检查用户是否有权访问指定设备

        Args:
            user: 当前用户
            device_id: 设备ID（数据库主键）
        """
        conditions = await self.conditions(user)
        result = await self.db.execute(
            select(Device.id).where(Device.id == device_id, *conditions)
        )
        return result.scalar_one_or_none() is not None

    async def can_access_device_by_imei(self, user: User, device_id: str) -> bool:
        """
        检查用户是否有权访问指定 IMEI 的设备

        Args:
            user: 当前用户
            device_id: 设备IMEI号
        """
        conditions = await self.conditions(user)
        result = await self.db.execute(
            select(Device.id).where(Device.device_id == device_id, *conditions)
        )
        return result.scalar_one_or_none() is not None
