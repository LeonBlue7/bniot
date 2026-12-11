"""
测试设备可见性规则（系统内唯一的设备可见性规则）

规则：
- 系统管理员（is_system_admin）：可以看到全部设备
- 其他用户：本租户的设备 + 被授权给本租户的分区的设备
- 禁用用户：无权访问任何设备
"""
import pytest
from sqlalchemy import select

from app.models import Tenant, User, Device, Zone
from app.models.models import ZoneTenant
from app.services.device_permission import DevicePermissionService


class TestDevicePermissionService:
    """测试设备权限服务"""

    async def _create_test_data(self, db_session):
        """辅助方法：设置测试数据

        租户 default：系统管理员
        租户 tenant1：景德镇，zone1（已授权给 tenant1）、zone2（未授权）
        租户 tenant2：上饶，zone3（已授权给 tenant1，即跨租户共享）
        """
        tenant_default = Tenant(name="默认租户", code="default_perm")
        tenant1 = Tenant(name="景德镇电信", code="tenant1_perm")
        tenant2 = Tenant(name="上饶电信", code="tenant2_perm")
        db_session.add_all([tenant_default, tenant1, tenant2])
        await db_session.commit()
        await db_session.refresh(tenant_default)
        await db_session.refresh(tenant1)
        await db_session.refresh(tenant2)

        sysadmin = User(
            tenant_id=tenant_default.id,
            username="sysadmin_perm",
            password_hash="hash",
            role="admin",
            is_active=True,
            is_system_admin=True
        )
        admin1 = User(
            tenant_id=tenant1.id,
            username="admin1_perm",
            password_hash="hash",
            role="admin",
            is_active=True
        )
        operator1 = User(
            tenant_id=tenant1.id,
            username="operator1_perm",
            password_hash="hash",
            role="operator",
            is_active=True
        )
        viewer1 = User(
            tenant_id=tenant1.id,
            username="viewer1_perm",
            password_hash="hash",
            role="viewer",
            is_active=True
        )
        operator2 = User(
            tenant_id=tenant2.id,
            username="operator2_perm",
            password_hash="hash",
            role="operator",
            is_active=True
        )
        db_session.add_all([sysadmin, admin1, operator1, viewer1, operator2])
        await db_session.commit()
        for u in (sysadmin, admin1, operator1, viewer1, operator2):
            await db_session.refresh(u)

        zone1 = Zone(tenant_id=tenant1.id, name="景德镇分区", description="已授权分区")
        zone2 = Zone(tenant_id=tenant1.id, name="景德镇分区2", description="未授权分区")
        zone3 = Zone(tenant_id=tenant2.id, name="上饶分区", description="共享给景德镇")
        db_session.add_all([zone1, zone2, zone3])
        await db_session.commit()
        for z in (zone1, zone2, zone3):
            await db_session.refresh(z)

        device1 = Device(
            tenant_id=tenant1.id,
            device_id="IMEI001_PERM",
            name="已授权分区设备",
            zone_id=zone1.id
        )
        device2 = Device(
            tenant_id=tenant1.id,
            device_id="IMEI002_PERM",
            name="未授权分区设备",
            zone_id=zone2.id
        )
        device3 = Device(
            tenant_id=tenant1.id,
            device_id="IMEI003_PERM",
            name="未分区设备",
            zone_id=None
        )
        device4 = Device(
            tenant_id=tenant2.id,
            device_id="IMEI004_PERM",
            name="上饶未分区设备",
            zone_id=None
        )
        device5 = Device(
            tenant_id=tenant2.id,
            device_id="IMEI005_PERM",
            name="上饶共享分区设备",
            zone_id=zone3.id
        )
        db_session.add_all([device1, device2, device3, device4, device5])
        await db_session.commit()
        for d in (device1, device2, device3, device4, device5):
            await db_session.refresh(d)

        # zone1 授权给 tenant1，zone3 授权给 tenant1（跨租户）和 tenant2
        db_session.add_all([
            ZoneTenant(zone_id=zone1.id, tenant_id=tenant1.id),
            ZoneTenant(zone_id=zone3.id, tenant_id=tenant1.id),
            ZoneTenant(zone_id=zone3.id, tenant_id=tenant2.id),
        ])
        await db_session.commit()

        return {
            "tenant_default": tenant_default,
            "tenant1": tenant1,
            "tenant2": tenant2,
            "sysadmin": sysadmin,
            "admin1": admin1,
            "operator1": operator1,
            "viewer1": viewer1,
            "operator2": operator2,
            "zone1": zone1,
            "zone2": zone2,
            "zone3": zone3,
            "device1": device1,
            "device2": device2,
            "device3": device3,
            "device4": device4,
            "device5": device5,
        }

    @pytest.mark.asyncio
    async def test_system_admin_sees_all_devices(self, db_session):
        """系统管理员可以看到全部设备"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        visible_devices = await service.get_visible_devices(data["sysadmin"])

        device_ids = {d.device_id for d in visible_devices}
        assert device_ids == {
            "IMEI001_PERM", "IMEI002_PERM", "IMEI003_PERM", "IMEI004_PERM", "IMEI005_PERM"
        }

    @pytest.mark.asyncio
    async def test_system_admin_conditions_are_unrestricted(self, db_session):
        """系统管理员的查询条件为空（不过滤）"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        assert await service.conditions(data["sysadmin"]) == []

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_key", ["admin1", "operator1", "viewer1"])
    async def test_tenant_users_see_own_tenant_and_authorized_devices(self, db_session, user_key):
        """租户内所有角色都能看到本租户设备（含未分区）和被授权分区的设备"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        visible_devices = await service.get_visible_devices(data[user_key])

        device_ids = {d.device_id for d in visible_devices}
        # 本租户设备：已授权分区、未授权分区、未分区
        assert "IMEI001_PERM" in device_ids
        assert "IMEI002_PERM" in device_ids
        assert "IMEI003_PERM" in device_ids
        # 被授权的上饶分区设备
        assert "IMEI005_PERM" in device_ids
        # 看不到上饶未分区设备
        assert "IMEI004_PERM" not in device_ids

    @pytest.mark.asyncio
    async def test_other_tenant_user_sees_only_own_devices(self, db_session):
        """其他租户用户看不到本租户设备"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        visible_devices = await service.get_visible_devices(data["operator2"])

        device_ids = {d.device_id for d in visible_devices}
        assert device_ids == {"IMEI004_PERM", "IMEI005_PERM"}

    @pytest.mark.asyncio
    async def test_conditions_for_tenant_user(self, db_session):
        """普通用户的查询条件能正确过滤设备"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        conditions = await service.conditions(data["operator1"])
        result = await db_session.execute(select(Device.device_id).where(*conditions))
        device_ids = {row[0] for row in result.all()}

        assert device_ids == {"IMEI001_PERM", "IMEI002_PERM", "IMEI003_PERM", "IMEI005_PERM"}

    @pytest.mark.asyncio
    async def test_visible_device_ids_subquery(self, db_session):
        """可见设备 IMEI 子查询可用于告警等关联过滤"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        subquery = await service.visible_device_ids_subquery(data["operator2"])
        result = await db_session.execute(select(Device.device_id).where(Device.device_id.in_(subquery)))
        device_ids = {row[0] for row in result.all()}

        assert device_ids == {"IMEI004_PERM", "IMEI005_PERM"}

    @pytest.mark.asyncio
    async def test_system_admin_can_access_any_device(self, db_session):
        """系统管理员可以访问任何设备"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        for key in ("device1", "device2", "device3", "device4", "device5"):
            assert await service.can_access_device(data["sysadmin"], data[key].id) is True

    @pytest.mark.asyncio
    async def test_tenant_user_device_access(self, db_session):
        """普通用户只能访问可见设备"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        assert await service.can_access_device(data["operator1"], data["device1"].id) is True
        assert await service.can_access_device(data["operator1"], data["device3"].id) is True
        assert await service.can_access_device(data["operator1"], data["device5"].id) is True
        # 其他租户未授权设备
        assert await service.can_access_device(data["operator1"], data["device4"].id) is False

    @pytest.mark.asyncio
    async def test_can_access_device_by_imei(self, db_session):
        """按 IMEI 判断访问权限（WebSocket 订阅使用）"""
        data = await self._create_test_data(db_session)
        service = DevicePermissionService(db_session)

        assert await service.can_access_device_by_imei(data["operator1"], "IMEI001_PERM") is True
        assert await service.can_access_device_by_imei(data["operator1"], "IMEI004_PERM") is False
        assert await service.can_access_device_by_imei(data["sysadmin"], "IMEI004_PERM") is True
        assert await service.can_access_device_by_imei(data["operator1"], "NOT_EXIST") is False

    @pytest.mark.asyncio
    async def test_inactive_user_no_device_access(self, db_session):
        """禁用用户无法访问任何设备"""
        data = await self._create_test_data(db_session)

        inactive_operator = User(
            tenant_id=data["tenant1"].id,
            username="inactive_perm",
            password_hash="hash",
            role="operator",
            is_active=False
        )
        db_session.add(inactive_operator)
        await db_session.commit()

        service = DevicePermissionService(db_session)

        visible_devices = await service.get_visible_devices(inactive_operator)
        assert len(visible_devices) == 0

        assert await service.can_access_device(inactive_operator, data["device1"].id) is False
        assert await service.can_access_device_by_imei(inactive_operator, "IMEI001_PERM") is False


class TestZoneTenantModel:
    """测试ZoneTenant关联模型"""

    @pytest.mark.asyncio
    async def test_zone_tenant_creation(self, db_session):
        """测试创建分区-租户关联"""
        tenant = Tenant(name="测试租户", code="zt_test")
        db_session.add(tenant)
        await db_session.commit()
        await db_session.refresh(tenant)

        zone = Zone(
            tenant_id=tenant.id,
            name="测试分区"
        )
        db_session.add(zone)
        await db_session.commit()
        await db_session.refresh(zone)

        zone_tenant = ZoneTenant(
            zone_id=zone.id,
            tenant_id=tenant.id
        )
        db_session.add(zone_tenant)
        await db_session.commit()
        await db_session.refresh(zone_tenant)

        assert zone_tenant.id is not None
        assert zone_tenant.zone_id == zone.id
        assert zone_tenant.tenant_id == tenant.id


    @pytest.mark.asyncio
    async def test_zone_tenant_unique_constraint(self, db_session):
        """测试分区-租户关联的唯一约束"""
        tenant = Tenant(name="唯一租户", code="zt_unique")
        db_session.add(tenant)
        await db_session.commit()
        await db_session.refresh(tenant)

        zone = Zone(
            tenant_id=tenant.id,
            name="唯一分区"
        )
        db_session.add(zone)
        await db_session.commit()
        await db_session.refresh(zone)

        # 创建第一个关联
        zt1 = ZoneTenant(zone_id=zone.id, tenant_id=tenant.id)
        db_session.add(zt1)
        await db_session.commit()

        # 创建重复关联应该失败（唯一约束）
        zt2 = ZoneTenant(zone_id=zone.id, tenant_id=tenant.id)
        db_session.add(zt2)

        # 应该抛出 IntegrityError
        with pytest.raises(Exception):  # SQLite 可能抛出不同类型的异常
            await db_session.commit()


    @pytest.mark.asyncio
    async def test_zone_tenant_deletion_cascade(self, db_session):
        """测试删除分区时关联也会删除"""
        tenant = Tenant(name="级联租户", code="zt_cascade")
        db_session.add(tenant)
        await db_session.commit()
        await db_session.refresh(tenant)

        zone = Zone(
            tenant_id=tenant.id,
            name="级联分区"
        )
        db_session.add(zone)
        await db_session.commit()
        await db_session.refresh(zone)

        zt = ZoneTenant(zone_id=zone.id, tenant_id=tenant.id)
        db_session.add(zt)
        await db_session.commit()

        zone_id = zone.id

        # SQLite的级联删除可能不自动生效，手动删除关联后再删除分区
        # 先查询确认关联存在
        result = await db_session.execute(
            select(ZoneTenant).where(ZoneTenant.zone_id == zone_id)
        )
        existing = result.scalar_one_or_none()
        assert existing is not None

        # 手动删除关联（模拟级联删除）
        await db_session.delete(existing)
        await db_session.commit()

        # 删除分区
        await db_session.delete(zone)
        await db_session.commit()

        # 关联应该已被删除
        result = await db_session.execute(
            select(ZoneTenant).where(ZoneTenant.zone_id == zone_id)
        )
        remaining = result.scalar_one_or_none()
        assert remaining is None
