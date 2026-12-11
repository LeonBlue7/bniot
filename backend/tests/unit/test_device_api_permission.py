"""
测试设备 API 的可见性过滤（集成）

可见性规则：
- 系统管理员：全部设备
- 其他用户：本租户的设备 + 被授权给本租户的分区的设备
"""
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.models import Tenant, User, Device, Zone, Alarm
from app.models.models import ZoneTenant
from app.services.auth import create_access_token


class TestDeviceAPIVisibility:
    """测试设备 API 的可见性过滤"""

    async def _create_test_data(self, db_session):
        """创建测试数据"""
        tenant_default = Tenant(name="默认租户", code="default_api_vis")
        tenant1 = Tenant(name="景德镇电信", code="tenant_api_vis_1")
        tenant2 = Tenant(name="上饶电信", code="tenant_api_vis_2")
        db_session.add_all([tenant_default, tenant1, tenant2])
        await db_session.commit()
        for t in (tenant_default, tenant1, tenant2):
            await db_session.refresh(t)

        sysadmin = User(
            tenant_id=tenant_default.id,
            username="sysadmin_api_vis",
            password_hash="hash",
            role="admin",
            is_active=True,
            is_system_admin=True
        )
        admin1 = User(
            tenant_id=tenant1.id,
            username="admin_api_vis",
            password_hash="hash",
            role="admin",
            is_active=True
        )
        operator1 = User(
            tenant_id=tenant1.id,
            username="operator_api_vis",
            password_hash="hash",
            role="operator",
            is_active=True
        )
        viewer1 = User(
            tenant_id=tenant1.id,
            username="viewer_api_vis",
            password_hash="hash",
            role="viewer",
            is_active=True
        )
        operator2 = User(
            tenant_id=tenant2.id,
            username="operator2_api_vis",
            password_hash="hash",
            role="operator",
            is_active=True
        )
        db_session.add_all([sysadmin, admin1, operator1, viewer1, operator2])
        await db_session.commit()
        for u in (sysadmin, admin1, operator1, viewer1, operator2):
            await db_session.refresh(u)

        zone1 = Zone(tenant_id=tenant1.id, name="景德镇分区")
        zone2 = Zone(tenant_id=tenant1.id, name="景德镇分区2")
        zone3 = Zone(tenant_id=tenant2.id, name="上饶分区")
        db_session.add_all([zone1, zone2, zone3])
        await db_session.commit()
        for z in (zone1, zone2, zone3):
            await db_session.refresh(z)

        device1 = Device(tenant_id=tenant1.id, device_id="IMEI_VIS_001", name="景德镇设备1", zone_id=zone1.id, is_online=True)
        device2 = Device(tenant_id=tenant1.id, device_id="IMEI_VIS_002", name="景德镇设备2", zone_id=zone2.id)
        device3 = Device(tenant_id=tenant1.id, device_id="IMEI_VIS_003", name="景德镇未分区设备", zone_id=None)
        device4 = Device(tenant_id=tenant2.id, device_id="IMEI_VIS_004", name="上饶未分区设备", zone_id=None)
        device5 = Device(tenant_id=tenant2.id, device_id="IMEI_VIS_005", name="上饶共享设备", zone_id=zone3.id, is_online=True)
        db_session.add_all([device1, device2, device3, device4, device5])
        await db_session.commit()
        for d in (device1, device2, device3, device4, device5):
            await db_session.refresh(d)

        db_session.add_all([
            ZoneTenant(zone_id=zone1.id, tenant_id=tenant1.id),
            ZoneTenant(zone_id=zone3.id, tenant_id=tenant1.id),
            ZoneTenant(zone_id=zone3.id, tenant_id=tenant2.id),
        ])

        alarm1 = Alarm(
            tenant_id=tenant1.id, device_id=device1.device_id, type="offline", severity="high",
            message="景德镇告警", details={}, is_resolved=False, occurred_at=datetime.now(UTC)
        )
        alarm4 = Alarm(
            tenant_id=tenant2.id, device_id=device4.device_id, type="offline", severity="high",
            message="上饶告警", details={}, is_resolved=False, occurred_at=datetime.now(UTC)
        )
        db_session.add_all([alarm1, alarm4])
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
            "alarm1": alarm1,
            "alarm4": alarm4,
        }

    def _get_token(self, user: User) -> str:
        """生成JWT token"""
        return create_access_token(
            data={"sub": user.username, "tenant_id": user.tenant_id}
        )

    def _client(self, test_app):
        return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")

    def _headers(self, user: User) -> dict:
        return {"Authorization": f"Bearer {self._get_token(user)}"}

    # ---------- 列表 ----------

    @pytest.mark.asyncio
    async def test_system_admin_sees_all_devices(self, db_session, test_app):
        """系统管理员可以看到全部设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.get("/api/devices", headers=self._headers(data["sysadmin"]))

        assert response.status_code == 200
        result = response.json()
        assert result["total"] == 5
        device_ids = {d["device_id"] for d in result["items"]}
        assert device_ids == {"IMEI_VIS_001", "IMEI_VIS_002", "IMEI_VIS_003", "IMEI_VIS_004", "IMEI_VIS_005"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_key", ["admin1", "operator1", "viewer1"])
    async def test_tenant_users_see_own_and_authorized_devices(self, db_session, test_app, user_key):
        """租户内用户看到本租户设备和被授权分区的设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.get("/api/devices", headers=self._headers(data[user_key]))

        assert response.status_code == 200
        result = response.json()
        assert result["total"] == 4
        device_ids = {d["device_id"] for d in result["items"]}
        assert device_ids == {"IMEI_VIS_001", "IMEI_VIS_002", "IMEI_VIS_003", "IMEI_VIS_005"}

    @pytest.mark.asyncio
    async def test_other_tenant_user_sees_only_own_devices(self, db_session, test_app):
        """其他租户用户只看到本租户设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.get("/api/devices", headers=self._headers(data["operator2"]))

        assert response.status_code == 200
        result = response.json()
        assert result["total"] == 2
        device_ids = {d["device_id"] for d in result["items"]}
        assert device_ids == {"IMEI_VIS_004", "IMEI_VIS_005"}

    @pytest.mark.asyncio
    async def test_tenant_user_cannot_filter_other_tenant_zone(self, db_session, test_app):
        """按分区过滤不能绕过可见性"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.get(
                "/api/devices",
                params={"zone_id": data["zone3"].id},
                headers=self._headers(data["operator1"])
            )

        assert response.status_code == 200
        result = response.json()
        # zone3 授权给了 tenant1，只能看到其中属于 tenant2 的共享设备
        assert {d["device_id"] for d in result["items"]} == {"IMEI_VIS_005"}

    # ---------- 仪表盘统计 ----------

    @pytest.mark.asyncio
    async def test_stats_follow_visibility(self, db_session, test_app):
        """仪表盘统计按可见性过滤"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            sysadmin_stats = (await client.get("/api/devices/stats", headers=self._headers(data["sysadmin"]))).json()
            tenant1_stats = (await client.get("/api/devices/stats", headers=self._headers(data["operator1"]))).json()
            tenant2_stats = (await client.get("/api/devices/stats", headers=self._headers(data["operator2"]))).json()

        assert sysadmin_stats["total_devices"] == 5
        assert sysadmin_stats["online_devices"] == 2
        assert sysadmin_stats["total_alarms"] == 2
        assert sysadmin_stats["unresolved_alarms"] == 2

        assert tenant1_stats["total_devices"] == 4
        assert tenant1_stats["online_devices"] == 2
        assert tenant1_stats["total_alarms"] == 1
        assert tenant1_stats["unresolved_alarms"] == 1

        assert tenant2_stats["total_devices"] == 2
        assert tenant2_stats["online_devices"] == 1
        assert tenant2_stats["total_alarms"] == 1

    # ---------- 单设备接口 ----------

    @pytest.mark.asyncio
    async def test_detail_of_invisible_device_returns_404(self, db_session, test_app):
        """不可见设备的详情返回 404"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            hidden = await client.get(f"/api/devices/{data['device4'].id}", headers=self._headers(data["operator1"]))
            shared = await client.get(f"/api/devices/{data['device5'].id}", headers=self._headers(data["operator1"]))
            sysadmin = await client.get(f"/api/devices/{data['device4'].id}", headers=self._headers(data["sysadmin"]))

        assert hidden.status_code == 404
        assert shared.status_code == 200
        assert sysadmin.status_code == 200

    @pytest.mark.asyncio
    async def test_control_of_invisible_device_returns_404(self, db_session, test_app, monkeypatch):
        """不可见设备的远程控制返回 404，且不发送 MQTT 消息"""
        data = await self._create_test_data(db_session)
        mqtt_mock = MagicMock()
        mqtt_mock.publish.return_value = True
        monkeypatch.setattr("app.api.endpoints.devices.get_mqtt_client", lambda: mqtt_mock)

        async with self._client(test_app) as client:
            hidden = await client.post(
                f"/api/devices/{data['device4'].id}/control",
                params={"airstate": 1},
                headers=self._headers(data["operator1"])
            )
            visible = await client.post(
                f"/api/devices/{data['device1'].id}/control",
                params={"airstate": 1},
                headers=self._headers(data["operator1"])
            )

        assert hidden.status_code == 404
        assert visible.status_code == 200
        assert mqtt_mock.publish.call_count == 1
        assert mqtt_mock.publish.call_args[0][0] == f"/down/{data['device1'].device_id}/ctr"

    @pytest.mark.asyncio
    @pytest.mark.parametrize("path", ["data", "events", "runtime", "params"])
    async def test_read_sub_resources_of_invisible_device_return_404(self, db_session, test_app, path):
        """不可见设备的历史数据、事件、运行时间、参数均返回 404"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.get(
                f"/api/devices/{data['device4'].id}/{path}",
                headers=self._headers(data["viewer1"])
            )

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_update_and_delete_invisible_device_return_404(self, db_session, test_app):
        """不可见设备不能修改或删除"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            update = await client.put(
                f"/api/devices/{data['device4'].id}",
                json={"name": "越权修改"},
                headers=self._headers(data["admin1"])
            )
            delete = await client.delete(
                f"/api/devices/{data['device4'].id}",
                headers=self._headers(data["admin1"])
            )

        assert update.status_code == 404
        assert delete.status_code == 404

    @pytest.mark.asyncio
    async def test_set_param_of_invisible_device_returns_403(self, db_session, test_app):
        """不可见设备不能设置参数"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/devices/{data['device4'].id}/set-param",
                json={"param_code": "101", "param_value": 1},
                headers=self._headers(data["operator1"])
            )

        assert response.status_code == 403

    # ---------- 批量接口 ----------

    @pytest.mark.asyncio
    async def test_batch_control_skips_invisible_devices(self, db_session, test_app, monkeypatch):
        """批量控制跳过不可见设备"""
        data = await self._create_test_data(db_session)
        mqtt_mock = MagicMock()
        mqtt_mock.publish.return_value = True
        monkeypatch.setattr("app.api.endpoints.devices.get_mqtt_client", lambda: mqtt_mock)

        async with self._client(test_app) as client:
            response = await client.post(
                "/api/devices/batch/control",
                json={"device_ids": [data["device1"].id, data["device4"].id], "airstate": 1},
                headers=self._headers(data["operator1"])
            )

        assert response.status_code == 200
        result = response.json()
        assert result["success_count"] == 1
        assert result["failed_count"] == 1
        assert mqtt_mock.publish.call_count == 1

    @pytest.mark.asyncio
    async def test_batch_delete_skips_invisible_devices(self, db_session, test_app):
        """批量删除跳过不可见设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                "/api/devices/batch/delete",
                json={"device_ids": [data["device1"].id, data["device4"].id]},
                headers=self._headers(data["admin1"])
            )

        assert response.status_code == 200
        result = response.json()
        assert result["success_count"] == 1
        assert result["failed_count"] == 1

    # ---------- 创建设备时的分区归属 ----------

    @pytest.mark.asyncio
    async def test_create_device_rejects_other_tenant_zone(self, db_session, test_app):
        """不能把设备放进其他租户的分区"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                "/api/devices",
                json={"device_id": "IMEI_VIS_NEW", "name": "越权设备", "zone_id": data["zone3"].id, "tenant_id": data["tenant1"].id},
                headers=self._headers(data["admin1"])
            )

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_create_device_ignores_tenant_id_of_normal_user(self, db_session, test_app):
        """普通用户创建设备时忽略请求中的 tenant_id"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                "/api/devices",
                json={"device_id": "IMEI_VIS_NEW2", "name": "新设备", "zone_id": None, "tenant_id": data["tenant2"].id},
                headers=self._headers(data["admin1"])
            )

        assert response.status_code == 201
        assert response.json()["tenant_id"] == data["tenant1"].id

    @pytest.mark.asyncio
    async def test_system_admin_can_create_device_for_tenant(self, db_session, test_app):
        """系统管理员可以为指定租户创建设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                "/api/devices",
                json={"device_id": "IMEI_VIS_NEW3", "name": "系统管理员创建", "zone_id": data["zone3"].id, "tenant_id": data["tenant2"].id},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 201
        assert response.json()["tenant_id"] == data["tenant2"].id

    @pytest.mark.asyncio
    async def test_update_device_rejects_other_tenant_zone(self, db_session, test_app):
        """不能把设备改到其他租户的分区"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.put(
                f"/api/devices/{data['device1'].id}",
                json={"zone_id": data["zone3"].id},
                headers=self._headers(data["admin1"])
            )

        assert response.status_code == 400

    # ---------- 告警 ----------

    @pytest.mark.asyncio
    async def test_alarms_follow_visibility(self, db_session, test_app):
        """告警列表和统计按可见设备过滤"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            tenant1_alarms = (await client.get("/api/alarms", headers=self._headers(data["operator1"]))).json()
            tenant1_stats = (await client.get("/api/alarms/stats", headers=self._headers(data["operator1"]))).json()
            sysadmin_alarms = (await client.get("/api/alarms", headers=self._headers(data["sysadmin"]))).json()
            hidden_detail = await client.get(f"/api/alarms/{data['alarm4'].id}", headers=self._headers(data["operator1"]))

        assert {a["device_id"] for a in tenant1_alarms} == {"IMEI_VIS_001"}
        assert tenant1_stats["total_alarms"] == 1
        assert len(sysadmin_alarms) == 2
        assert hidden_detail.status_code == 404


class TestCrossTenantReadOnly:
    """跨租户授权只读：被授权租户可以查看其他租户的设备，但不能操作"""

    async def _create_test_data(self, db_session):
        tenant_default = Tenant(name="默认租户", code="default_ro")
        tenant1 = Tenant(name="景德镇电信", code="tenant_ro_1")
        tenant2 = Tenant(name="上饶电信", code="tenant_ro_2")
        db_session.add_all([tenant_default, tenant1, tenant2])
        await db_session.commit()
        for t in (tenant_default, tenant1, tenant2):
            await db_session.refresh(t)

        sysadmin = User(tenant_id=tenant_default.id, username="sysadmin_ro", password_hash="hash", role="admin", is_active=True, is_system_admin=True)
        admin1 = User(tenant_id=tenant1.id, username="admin_ro_1", password_hash="hash", role="admin", is_active=True)
        operator1 = User(tenant_id=tenant1.id, username="operator_ro_1", password_hash="hash", role="operator", is_active=True)
        operator2 = User(tenant_id=tenant2.id, username="operator_ro_2", password_hash="hash", role="operator", is_active=True)
        db_session.add_all([sysadmin, admin1, operator1, operator2])
        await db_session.commit()
        for u in (sysadmin, admin1, operator1, operator2):
            await db_session.refresh(u)

        zone1 = Zone(tenant_id=tenant1.id, name="景德镇分区")
        zone3 = Zone(tenant_id=tenant2.id, name="上饶分区")
        db_session.add_all([zone1, zone3])
        await db_session.commit()
        await db_session.refresh(zone1)
        await db_session.refresh(zone3)

        device1 = Device(tenant_id=tenant1.id, device_id="IMEI_RO_001", name="景德镇设备", zone_id=zone1.id, is_online=True)
        device5 = Device(tenant_id=tenant2.id, device_id="IMEI_RO_005", name="上饶共享设备", zone_id=zone3.id, is_online=True)
        db_session.add_all([device1, device5])
        await db_session.commit()
        await db_session.refresh(device1)
        await db_session.refresh(device5)

        # 上饶分区授权给景德镇电信（跨租户共享）
        db_session.add_all([
            ZoneTenant(zone_id=zone3.id, tenant_id=tenant1.id),
            ZoneTenant(zone_id=zone3.id, tenant_id=tenant2.id),
        ])
        alarm5 = Alarm(
            tenant_id=tenant2.id, device_id=device5.device_id, type="offline", severity="high",
            message="上饶共享设备告警", details={}, is_resolved=False, occurred_at=datetime.now(UTC)
        )
        db_session.add(alarm5)
        await db_session.commit()
        await db_session.refresh(alarm5)

        return {
            "sysadmin": sysadmin,
            "admin1": admin1,
            "operator1": operator1,
            "operator2": operator2,
            "zone1": zone1,
            "zone3": zone3,
            "device1": device1,
            "device5": device5,
            "alarm5": alarm5,
        }

    def _headers(self, user: User) -> dict:
        token = create_access_token(data={"sub": user.username, "tenant_id": user.tenant_id})
        return {"Authorization": f"Bearer {token}"}

    def _client(self, test_app):
        return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")

    @pytest.mark.asyncio
    async def test_shared_device_is_visible(self, db_session, test_app):
        """被授权租户可以查看共享分区的设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            detail = await client.get(f"/api/devices/{data['device5'].id}", headers=self._headers(data["operator1"]))
            history = await client.get(f"/api/devices/{data['device5'].id}/data", headers=self._headers(data["operator1"]))
            alarms = await client.get("/api/alarms", headers=self._headers(data["operator1"]))

        assert detail.status_code == 200
        assert history.status_code == 200
        assert {a["device_id"] for a in alarms.json()} == {"IMEI_RO_005"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_key", ["admin1", "operator1"])
    async def test_shared_device_cannot_be_operated(self, db_session, test_app, monkeypatch, user_key):
        """被授权租户不能控制、修改、删除、设参共享设备"""
        data = await self._create_test_data(db_session)
        mqtt_mock = MagicMock()
        mqtt_mock.publish.return_value = True
        monkeypatch.setattr("app.api.endpoints.devices.get_mqtt_client", lambda: mqtt_mock)
        headers = self._headers(data[user_key])
        device_id = data["device5"].id

        async with self._client(test_app) as client:
            control = await client.post(f"/api/devices/{device_id}/control", params={"airstate": 0}, headers=headers)
            update = await client.put(f"/api/devices/{device_id}", json={"name": "越权改名"}, headers=headers)
            delete = await client.delete(f"/api/devices/{device_id}", headers=headers)
            set_param = await client.post(
                f"/api/devices/{device_id}/set-param",
                json={"param_code": "101", "param_value": 0},
                headers=headers
            )

        assert control.status_code == 403
        assert update.status_code == 403
        assert delete.status_code == 403
        assert set_param.status_code == 403
        assert mqtt_mock.publish.call_count == 0
        await db_session.refresh(data["device5"])
        assert data["device5"].name == "上饶共享设备"

    @pytest.mark.asyncio
    async def test_shared_device_batch_operations_are_skipped(self, db_session, test_app, monkeypatch):
        """批量操作跳过共享设备，并说明原因"""
        data = await self._create_test_data(db_session)
        mqtt_mock = MagicMock()
        mqtt_mock.publish.return_value = True
        monkeypatch.setattr("app.api.endpoints.devices.get_mqtt_client", lambda: mqtt_mock)
        headers = self._headers(data["admin1"])
        ids = [data["device1"].id, data["device5"].id]

        async with self._client(test_app) as client:
            control = await client.post("/api/devices/batch/control", json={"device_ids": ids, "airstate": 0}, headers=headers)
            move = await client.post("/api/devices/batch/move-zone", json={"device_ids": ids, "zone_id": None}, headers=headers)
            detect = await client.post("/api/devices/batch/detect-version", json={"device_ids": ids}, headers=headers)
            set_param = await client.post("/api/devices/batch/set-param", json={"device_ids": ids, "params": {"101": 0}}, headers=headers)
            delete = await client.post("/api/devices/batch/delete", json={"device_ids": ids}, headers=headers)

        for response in (control, move, detect, set_param):
            assert response.status_code == 200, response.text
            result = response.json()
            assert result["success_count"] == 1
            assert result["failed_count"] == 1
            assert result["failed_details"][0]["reason"] == "无权操作其他租户的设备"

        assert delete.status_code == 200
        assert delete.json()["success_count"] == 1
        assert delete.json()["failed_details"][0]["reason"] == "无权操作其他租户的设备"
        # 只有本租户设备被下发命令（控制 + 版本检测 + 设参各一次）
        assert mqtt_mock.publish.call_count == 3

    @pytest.mark.asyncio
    async def test_shared_device_alarm_cannot_be_handled(self, db_session, test_app):
        """被授权租户不能处理共享设备的告警"""
        data = await self._create_test_data(db_session)
        headers = self._headers(data["admin1"])

        async with self._client(test_app) as client:
            single = await client.patch(f"/api/alarms/{data['alarm5'].id}/handle", headers=headers)
            batch = await client.patch("/api/alarms/batch-handle", json={"alarm_ids": [data["alarm5"].id]}, headers=headers)

        assert single.status_code == 403
        assert batch.status_code == 200
        assert batch.json()["handled_count"] == 0
        await db_session.refresh(data["alarm5"])
        assert data["alarm5"].is_resolved is False

    @pytest.mark.asyncio
    async def test_owner_and_system_admin_can_operate(self, db_session, test_app, monkeypatch):
        """设备所属租户和系统管理员可以操作"""
        data = await self._create_test_data(db_session)
        mqtt_mock = MagicMock()
        mqtt_mock.publish.return_value = True
        monkeypatch.setattr("app.api.endpoints.devices.get_mqtt_client", lambda: mqtt_mock)

        async with self._client(test_app) as client:
            owner = await client.post(
                f"/api/devices/{data['device5'].id}/control",
                params={"airstate": 0},
                headers=self._headers(data["operator2"])
            )
            sysadmin = await client.post(
                f"/api/devices/{data['device5'].id}/control",
                params={"airstate": 0},
                headers=self._headers(data["sysadmin"])
            )

        assert owner.status_code == 200
        assert sysadmin.status_code == 200
        assert mqtt_mock.publish.call_count == 2
