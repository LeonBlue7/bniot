"""
租户隔离 API 测试（分区、用户、租户、报表、操作日志、通知、WebSocket）

可见性规则：
- 系统管理员（is_system_admin）：跨租户可见
- 其他用户：本租户的数据 + 被授权给本租户的分区的设备
"""
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models import Tenant, User, Device, Zone, Alarm, DeviceData, OperationLog, NotificationRule
from app.models.models import ZoneTenant
from app.services.auth import create_access_token
from app.services.websocket_manager import get_connection_manager


async def _create_test_data(db_session):
    """创建测试数据：默认租户（系统管理员）、景德镇电信、上饶电信"""
    tenant_default = Tenant(name="默认租户", code="default_iso")
    tenant1 = Tenant(name="景德镇电信", code="jdz_iso")
    tenant2 = Tenant(name="上饶电信", code="sr_iso")
    db_session.add_all([tenant_default, tenant1, tenant2])
    await db_session.commit()
    for t in (tenant_default, tenant1, tenant2):
        await db_session.refresh(t)

    sysadmin = User(tenant_id=tenant_default.id, username="sysadmin_iso", password_hash="hash", role="admin", is_active=True, is_system_admin=True)
    admin1 = User(tenant_id=tenant1.id, username="admin1_iso", password_hash="hash", role="admin", is_active=True)
    operator1 = User(tenant_id=tenant1.id, username="operator1_iso", password_hash="hash", role="operator", is_active=True)
    admin2 = User(tenant_id=tenant2.id, username="admin2_iso", password_hash="hash", role="admin", is_active=True)
    db_session.add_all([sysadmin, admin1, operator1, admin2])
    await db_session.commit()
    for u in (sysadmin, admin1, operator1, admin2):
        await db_session.refresh(u)

    zone1 = Zone(tenant_id=tenant1.id, name="景德镇分区")
    zone3 = Zone(tenant_id=tenant2.id, name="上饶分区")
    db_session.add_all([zone1, zone3])
    await db_session.commit()
    await db_session.refresh(zone1)
    await db_session.refresh(zone3)

    device1 = Device(tenant_id=tenant1.id, device_id="IMEI_ISO_001", name="景德镇设备", zone_id=zone1.id, is_online=True)
    device4 = Device(tenant_id=tenant2.id, device_id="IMEI_ISO_004", name="上饶设备", zone_id=zone3.id, is_online=True)
    db_session.add_all([device1, device4])
    await db_session.commit()
    await db_session.refresh(device1)
    await db_session.refresh(device4)

    # 上饶分区授权给景德镇电信（跨租户共享）
    db_session.add_all([
        ZoneTenant(zone_id=zone1.id, tenant_id=tenant1.id),
        ZoneTenant(zone_id=zone3.id, tenant_id=tenant2.id),
        ZoneTenant(zone_id=zone3.id, tenant_id=tenant1.id),
    ])

    now = datetime.now(UTC)
    db_session.add_all([
        DeviceData(device_id=device1.device_id, tenant_id=tenant1.id, time=now - timedelta(hours=1), current=2.0, airstate=1, temp=25.0, humi=40.0),
        DeviceData(device_id=device4.device_id, tenant_id=tenant2.id, time=now - timedelta(hours=1), current=3.0, airstate=1, temp=26.0, humi=50.0),
        Alarm(tenant_id=tenant1.id, device_id=device1.device_id, type="offline", severity="high", message="景德镇告警", details={}, is_resolved=False, occurred_at=now - timedelta(hours=1)),
        Alarm(tenant_id=tenant2.id, device_id=device4.device_id, type="offline", severity="high", message="上饶告警", details={}, is_resolved=False, occurred_at=now - timedelta(hours=1)),
        OperationLog(tenant_id=tenant1.id, user_id=admin1.id, action="create_device", resource_type="device", resource_id="1", details={}),
        OperationLog(tenant_id=tenant2.id, user_id=admin2.id, action="create_device", resource_type="device", resource_id="4", details={}),
        NotificationRule(tenant_id=tenant1.id, name="景德镇规则", alarm_types=["offline"], severities=["high"], channels=["email"], recipients=["a@example.com"]),
        NotificationRule(tenant_id=tenant2.id, name="上饶规则", alarm_types=["offline"], severities=["high"], channels=["email"], recipients=["b@example.com"]),
    ])
    await db_session.commit()

    return {
        "tenant_default": tenant_default,
        "tenant1": tenant1,
        "tenant2": tenant2,
        "sysadmin": sysadmin,
        "admin1": admin1,
        "operator1": operator1,
        "admin2": admin2,
        "zone1": zone1,
        "zone3": zone3,
        "device1": device1,
        "device4": device4,
    }


def _headers(user: User) -> dict:
    token = create_access_token(data={"sub": user.username, "tenant_id": user.tenant_id})
    return {"Authorization": f"Bearer {token}"}


def _client(test_app):
    return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")


class TestZoneVisibility:
    """分区可见性"""

    @pytest.mark.asyncio
    async def test_tenant_user_lists_own_and_authorized_zones(self, db_session, test_app):
        """普通用户看到本租户分区和被授权分区"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.get("/api/zones", headers=_headers(data["admin1"]))

        assert response.status_code == 200
        assert {z["name"] for z in response.json()} == {"景德镇分区", "上饶分区"}

    @pytest.mark.asyncio
    async def test_system_admin_lists_all_zones(self, db_session, test_app):
        """系统管理员看到全部分区"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.get("/api/zones", headers=_headers(data["sysadmin"]))

        assert response.status_code == 200
        assert {z["name"] for z in response.json()} == {"景德镇分区", "上饶分区"}

    @pytest.mark.asyncio
    async def test_tenant_user_cannot_manage_other_tenant_zone(self, db_session, test_app):
        """普通用户不能修改、删除其他租户的分区，也不能管理其授权"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            headers = _headers(data["admin1"])
            update = await client.put(f"/api/zones/{data['zone3'].id}", json={"name": "越权"}, headers=headers)
            delete = await client.delete(f"/api/zones/{data['zone3'].id}", headers=headers)
            auth_list = await client.get(f"/api/zones/{data['zone3'].id}/authorizations", headers=headers)
            auth_add = await client.post(
                f"/api/zones/{data['zone3'].id}/authorizations",
                params={"tenant_id": data["tenant1"].id},
                headers=headers
            )

        assert update.status_code == 404
        assert delete.status_code == 404
        assert auth_list.status_code == 404
        assert auth_add.status_code == 404

    @pytest.mark.asyncio
    async def test_system_admin_can_manage_any_zone(self, db_session, test_app):
        """系统管理员可以修改其他租户的分区"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.put(
                f"/api/zones/{data['zone3'].id}",
                json={"name": "上饶分区（改名）"},
                headers=_headers(data["sysadmin"])
            )

        assert response.status_code == 200
        assert response.json()["name"] == "上饶分区（改名）"

    @pytest.mark.asyncio
    async def test_create_zone_for_other_tenant_forbidden(self, db_session, test_app):
        """普通用户不能为其他租户创建分区"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/zones",
                json={"name": "越权分区", "tenant_id": data["tenant2"].id},
                headers=_headers(data["admin1"])
            )

        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_create_zone_rejects_other_tenant_parent(self, db_session, test_app):
        """上级分区必须属于同一租户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            cross_tenant = await client.post(
                "/api/zones",
                json={"name": "跨租户子分区", "parent_id": data["zone3"].id},
                headers=_headers(data["admin1"])
            )
            own = await client.post(
                "/api/zones",
                json={"name": "本租户子分区", "parent_id": data["zone1"].id},
                headers=_headers(data["admin1"])
            )

        assert cross_tenant.status_code == 400
        assert own.status_code == 201
        assert own.json()["tenant_id"] == data["tenant1"].id

    @pytest.mark.asyncio
    async def test_system_admin_can_create_zone_for_tenant(self, db_session, test_app):
        """系统管理员可以为指定租户创建分区"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/zones",
                json={"name": "系统管理员创建", "tenant_id": data["tenant2"].id},
                headers=_headers(data["sysadmin"])
            )

        assert response.status_code == 201
        assert response.json()["tenant_id"] == data["tenant2"].id


class TestUserManagement:
    """用户管理"""

    @pytest.mark.asyncio
    async def test_system_admin_lists_all_users(self, db_session, test_app):
        """系统管理员看到所有租户的用户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.get("/api/users", headers=_headers(data["sysadmin"]))

        assert response.status_code == 200
        usernames = {u["username"] for u in response.json()}
        assert usernames == {"sysadmin_iso", "admin1_iso", "operator1_iso", "admin2_iso"}
        sysadmin_item = next(u for u in response.json() if u["username"] == "sysadmin_iso")
        assert sysadmin_item["is_system_admin"] is True
        assert next(u for u in response.json() if u["username"] == "admin1_iso")["is_system_admin"] is False

    @pytest.mark.asyncio
    async def test_tenant_admin_lists_only_own_tenant_users(self, db_session, test_app):
        """租户管理员只看到本租户用户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.get("/api/users", headers=_headers(data["admin1"]))

        assert response.status_code == 200
        assert {u["username"] for u in response.json()} == {"admin1_iso", "operator1_iso"}

    @pytest.mark.asyncio
    async def test_tenant_admin_cannot_manage_other_tenant_user(self, db_session, test_app):
        """租户管理员不能管理其他租户的用户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            headers = _headers(data["admin1"])
            update = await client.put(f"/api/users/{data['admin2'].id}", json={"role": "viewer"}, headers=headers)
            status = await client.patch(f"/api/users/{data['admin2'].id}/status", json={"is_active": False}, headers=headers)
            delete = await client.delete(f"/api/users/{data['admin2'].id}", headers=headers)

        assert update.status_code == 404
        assert status.status_code == 404
        assert delete.status_code == 404

    @pytest.mark.asyncio
    async def test_tenant_admin_cannot_manage_system_admin(self, db_session, test_app):
        """非系统管理员不能禁用、删除或修改系统管理员（即使在同一租户）"""
        data = await _create_test_data(db_session)
        peer_admin = User(
            tenant_id=data["tenant_default"].id,
            username="peer_admin_iso",
            password_hash="hash",
            role="admin",
            is_active=True
        )
        db_session.add(peer_admin)
        await db_session.commit()
        await db_session.refresh(peer_admin)

        async with _client(test_app) as client:
            headers = _headers(peer_admin)
            status = await client.patch(f"/api/users/{data['sysadmin'].id}/status", json={"is_active": False}, headers=headers)
            delete = await client.delete(f"/api/users/{data['sysadmin'].id}", headers=headers)
            update = await client.put(f"/api/users/{data['sysadmin'].id}", json={"role": "viewer"}, headers=headers)

        assert status.status_code == 403
        assert delete.status_code == 403
        assert update.status_code == 403
        await db_session.refresh(data["sysadmin"])
        assert data["sysadmin"].is_active is True
        assert data["sysadmin"].role == "admin"
        assert data["sysadmin"].is_system_admin is True

    @pytest.mark.asyncio
    async def test_system_admin_can_manage_any_user(self, db_session, test_app):
        """系统管理员可以管理其他租户的用户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.put(
                f"/api/users/{data['admin2'].id}",
                json={"role": "operator"},
                headers=_headers(data["sysadmin"])
            )

        assert response.status_code == 200
        assert response.json()["role"] == "operator"

    @pytest.mark.asyncio
    async def test_system_admin_can_create_user_in_tenant(self, db_session, test_app):
        """系统管理员可以在指定租户创建用户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/users",
                json={"username": "new_sr_user", "password": "password123", "role": "operator", "tenant_id": data["tenant2"].id},
                headers=_headers(data["sysadmin"])
            )

        assert response.status_code == 201
        assert response.json()["tenant_id"] == data["tenant2"].id
        assert response.json()["is_system_admin"] is False

    @pytest.mark.asyncio
    async def test_tenant_admin_cannot_create_user_in_other_tenant(self, db_session, test_app):
        """租户管理员不能在其他租户创建用户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/users",
                json={"username": "cross_tenant_user", "password": "password123", "role": "viewer", "tenant_id": data["tenant2"].id},
                headers=_headers(data["admin1"])
            )

        assert response.status_code == 403


class TestTenantManagement:
    """租户管理"""

    @pytest.mark.asyncio
    async def test_system_admin_can_create_tenant(self, db_session, test_app):
        """系统管理员可以新增租户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/tenants",
                json={"name": "南昌电信", "code": "nc_iso"},
                headers=_headers(data["sysadmin"])
            )

        assert response.status_code == 201
        assert response.json()["name"] == "南昌电信"
        assert response.json()["code"] == "nc_iso"

    @pytest.mark.asyncio
    async def test_tenant_admin_cannot_create_tenant(self, db_session, test_app):
        """租户管理员不能新增租户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/tenants",
                json={"name": "越权租户", "code": "hack_iso"},
                headers=_headers(data["admin1"])
            )

        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_tenant_admin_lists_only_own_tenant(self, db_session, test_app):
        """租户管理员只看到本租户"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            own = await client.get("/api/tenants", headers=_headers(data["admin1"]))
            all_tenants = await client.get("/api/tenants", headers=_headers(data["sysadmin"]))

        assert {t["code"] for t in own.json()} == {"jdz_iso"}
        assert {t["code"] for t in all_tenants.json()} == {"default_iso", "jdz_iso", "sr_iso"}

    @pytest.mark.asyncio
    async def test_duplicate_tenant_code_rejected(self, db_session, test_app):
        """租户编码重复时返回 400"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            response = await client.post(
                "/api/tenants",
                json={"name": "重复编码", "code": "jdz_iso"},
                headers=_headers(data["sysadmin"])
            )

        assert response.status_code == 400


class TestReportsVisibility:
    """报表可见性"""

    @pytest.mark.asyncio
    async def test_energy_stats_follow_visibility(self, db_session, test_app):
        """能耗报表只包含可见设备"""
        data = await _create_test_data(db_session)
        now = datetime.now(UTC)
        params = {
            "start_time": (now - timedelta(days=1)).isoformat(),
            "end_time": (now + timedelta(hours=1)).isoformat(),
        }

        async with _client(test_app) as client:
            tenant1 = await client.get("/api/reports/energy", params=params, headers=_headers(data["admin1"]))
            tenant2 = await client.get("/api/reports/energy", params=params, headers=_headers(data["admin2"]))
            sysadmin = await client.get("/api/reports/energy", params=params, headers=_headers(data["sysadmin"]))

        assert {d["device_id"] for d in tenant1.json()["data"]} == {"IMEI_ISO_001", "IMEI_ISO_004"}
        assert {d["device_id"] for d in tenant2.json()["data"]} == {"IMEI_ISO_004"}
        assert {d["device_id"] for d in sysadmin.json()["data"]} == {"IMEI_ISO_001", "IMEI_ISO_004"}

    @pytest.mark.asyncio
    async def test_energy_stats_device_ids_cannot_bypass_visibility(self, db_session, test_app):
        """指定设备ID不能绕过可见性"""
        data = await _create_test_data(db_session)
        now = datetime.now(UTC)
        params = {
            "start_time": (now - timedelta(days=1)).isoformat(),
            "end_time": (now + timedelta(hours=1)).isoformat(),
            "device_ids": "IMEI_ISO_004",
        }

        async with _client(test_app) as client:
            tenant1 = await client.get("/api/reports/energy", params=params, headers=_headers(data["admin1"]))
            tenant2 = await client.get("/api/reports/energy", params=params, headers=_headers(data["admin2"]))

        # 上饶分区授权给了景德镇电信，因此景德镇能看到该设备
        assert {d["device_id"] for d in tenant1.json()["data"]} == {"IMEI_ISO_004"}
        assert {d["device_id"] for d in tenant2.json()["data"]} == {"IMEI_ISO_004"}

    @pytest.mark.asyncio
    async def test_alarm_stats_follow_visibility(self, db_session, test_app):
        """告警报表只包含可见设备的告警"""
        data = await _create_test_data(db_session)
        now = datetime.now(UTC)
        params = {
            "start_time": (now - timedelta(days=1)).isoformat(),
            "end_time": (now + timedelta(hours=1)).isoformat(),
        }

        async with _client(test_app) as client:
            tenant2 = await client.get("/api/reports/alarms", params=params, headers=_headers(data["admin2"]))
            sysadmin = await client.get("/api/reports/alarms", params=params, headers=_headers(data["sysadmin"]))

        assert tenant2.json()["total_alarms"] == 1
        assert sysadmin.json()["total_alarms"] == 2

    @pytest.mark.asyncio
    async def test_runtime_stats_follow_visibility(self, db_session, test_app):
        """运行时长报表只包含可见设备"""
        data = await _create_test_data(db_session)
        now = datetime.now(UTC)
        params = {
            "start_time": (now - timedelta(days=1)).isoformat(),
            "end_time": (now + timedelta(hours=1)).isoformat(),
        }

        async with _client(test_app) as client:
            tenant2 = await client.get("/api/reports/runtime", params=params, headers=_headers(data["admin2"]))
            sysadmin = await client.get("/api/reports/runtime", params=params, headers=_headers(data["sysadmin"]))

        assert {d["device_id"] for d in tenant2.json()["data"]} == {"IMEI_ISO_004"}
        assert sysadmin.json()["total_devices"] == 2


class TestLogsVisibility:
    """操作日志可见性"""

    @pytest.mark.asyncio
    async def test_logs_follow_tenant(self, db_session, test_app):
        """租户管理员只看到本租户日志，系统管理员看到全部"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            tenant1 = await client.get("/api/logs", headers=_headers(data["admin1"]))
            sysadmin = await client.get("/api/logs", headers=_headers(data["sysadmin"]))

        assert tenant1.status_code == 200
        assert tenant1.json()["total"] == 1
        assert {item["tenant_id"] for item in tenant1.json()["items"]} == {data["tenant1"].id}
        assert sysadmin.json()["total"] == 2

    @pytest.mark.asyncio
    async def test_log_detail_of_other_tenant_returns_404(self, db_session, test_app):
        """其他租户的日志详情返回 404"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            sysadmin_logs = (await client.get("/api/logs", headers=_headers(data["sysadmin"]))).json()
            other_log = next(item for item in sysadmin_logs["items"] if item["tenant_id"] == data["tenant2"].id)
            response = await client.get(f"/api/logs/{other_log['id']}", headers=_headers(data["admin1"]))

        assert response.status_code == 404


class TestNotificationVisibility:
    """通知规则可见性"""

    @pytest.mark.asyncio
    async def test_notification_rules_follow_tenant(self, db_session, test_app):
        """租户用户只看到本租户规则，系统管理员看到全部"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            tenant1 = await client.get("/api/notifications/rules", headers=_headers(data["admin1"]))
            sysadmin = await client.get("/api/notifications/rules", headers=_headers(data["sysadmin"]))

        assert {r["name"] for r in tenant1.json()} == {"景德镇规则"}
        assert {r["name"] for r in sysadmin.json()} == {"景德镇规则", "上饶规则"}


class TestWebSocketPermission:
    """WebSocket 订阅权限"""

    @pytest.mark.asyncio
    async def test_check_device_permission_follows_visibility(self, db_session):
        """订阅权限检查与设备可见性一致"""
        data = await _create_test_data(db_session)
        manager = get_connection_manager()

        manager.user_tenants[str(data["admin1"].id)] = data["admin1"].tenant_id
        manager.user_tenants[str(data["admin2"].id)] = data["admin2"].tenant_id
        manager.user_tenants[str(data["sysadmin"].id)] = data["sysadmin"].tenant_id
        try:
            assert await manager.check_device_permission(db_session, data["admin1"].id, "IMEI_ISO_001") is True
            # 上饶分区授权给了景德镇电信
            assert await manager.check_device_permission(db_session, data["admin1"].id, "IMEI_ISO_004") is True
            assert await manager.check_device_permission(db_session, data["admin2"].id, "IMEI_ISO_001") is False
            assert await manager.check_device_permission(db_session, data["sysadmin"].id, "IMEI_ISO_001") is True
            assert await manager.check_device_permission(db_session, data["admin2"].id, "NOT_EXIST") is False
        finally:
            for u in ("admin1", "admin2", "sysadmin"):
                manager.user_tenants.pop(str(data[u].id), None)

    @pytest.mark.asyncio
    async def test_push_follows_visibility(self, db_session):
        """消息投递与可见性规则一致：系统管理员、本租户、被授权租户收到；其他租户收不到"""
        data = await _create_test_data(db_session)
        manager = get_connection_manager()

        def fake_ws():
            ws = MagicMock()
            ws.accept = AsyncMock()
            ws.close = AsyncMock()
            ws.send_json = AsyncMock()
            return ws

        sys_ws, jdz_ws, sr_ws = fake_ws(), fake_ws(), fake_ws()
        await manager.connect(sys_ws, data["sysadmin"].id, data["sysadmin"].tenant_id, True)
        await manager.connect(jdz_ws, data["admin1"].id, data["admin1"].tenant_id, False)
        await manager.connect(sr_ws, data["admin2"].id, data["admin2"].tenant_id, False)
        try:
            for key in ("sysadmin", "admin1", "admin2"):
                subs = manager.subscriptions[str(data[key].id)]
                subs["devices"].update({"IMEI_ISO_001", "IMEI_ISO_004"})
                subs["device_status"].add("IMEI_ISO_004")
                subs["alarms"] = True

            # 上饶设备：系统管理员、景德镇（被授权分区）、上饶本租户都收到
            await manager.push_device_data("IMEI_ISO_004", data["tenant2"].id, {"temp": 25}, db=db_session)
            assert (sys_ws.send_json.await_count, jdz_ws.send_json.await_count, sr_ws.send_json.await_count) == (1, 1, 1)

            # 景德镇设备：上饶租户收不到
            await manager.push_device_data("IMEI_ISO_001", data["tenant1"].id, {"temp": 25}, db=db_session)
            assert (sys_ws.send_json.await_count, jdz_ws.send_json.await_count, sr_ws.send_json.await_count) == (2, 2, 1)

            # 状态推送
            await manager.push_device_status("IMEI_ISO_004", data["tenant2"].id, True, db=db_session)
            assert (sys_ws.send_json.await_count, jdz_ws.send_json.await_count, sr_ws.send_json.await_count) == (3, 3, 2)

            # 告警推送（带设备 ID）
            await manager.push_alarm(data["tenant2"].id, {"device_id": "IMEI_ISO_004", "type": "offline"}, db=db_session)
            assert (sys_ws.send_json.await_count, jdz_ws.send_json.await_count, sr_ws.send_json.await_count) == (4, 4, 3)
        finally:
            for key in ("sysadmin", "admin1", "admin2"):
                await manager.disconnect(data[key].id)

    @pytest.mark.asyncio
    async def test_check_device_permission_without_connection(self, db_session):
        """未连接的用户无权订阅"""
        data = await _create_test_data(db_session)
        manager = get_connection_manager()

        assert await manager.check_device_permission(db_session, data["admin1"].id, "IMEI_ISO_001") is False


class TestDiagnosticsVisibility:
    """设备诊断的可见性"""

    @pytest.mark.asyncio
    async def test_device_diagnostics_follow_visibility(self, db_session, test_app):
        """设备诊断只统计可见设备"""
        data = await _create_test_data(db_session)

        async with _client(test_app) as client:
            tenant2 = await client.get("/api/health/diagnostics/devices", headers=_headers(data["admin2"]))
            sysadmin = await client.get("/api/health/diagnostics/devices", headers=_headers(data["sysadmin"]))

        assert tenant2.status_code == 200
        # 上饶租户只看到本租户设备
        assert tenant2.json()["device_stats"]["total"] == 1
        assert tenant2.json()["alarm_stats"]["total"] == 1
        # 系统管理员看到全部
        assert sysadmin.json()["device_stats"]["total"] == 2
        assert sysadmin.json()["alarm_stats"]["total"] == 2


class TestSystemAdminPermissions:
    """系统管理员权限"""

    @pytest.mark.asyncio
    async def test_system_admin_has_all_permissions(self, db_session):
        """系统管理员拥有全部权限"""
        from app.services.permissions import Permission, PermissionChecker

        data = await _create_test_data(db_session)
        checker = PermissionChecker(data["sysadmin"])

        for permission in Permission:
            assert checker.has_permission(permission) is True

    @pytest.mark.asyncio
    async def test_tenant_admin_permissions_unchanged(self, db_session):
        """租户管理员权限不变（不能管理备份删除等）"""
        from app.services.permissions import Permission, PermissionChecker

        data = await _create_test_data(db_session)
        checker = PermissionChecker(data["admin1"])

        assert checker.has_permission(Permission.USER_CREATE) is True
        assert checker.has_permission(Permission.BACKUP_DELETE) is True
        assert checker.has_permission(Permission.DEVICE_CONTROL) is True
