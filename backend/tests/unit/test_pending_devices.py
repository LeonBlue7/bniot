"""
待注册设备测试

规则：未知 IMEI 的设备上线时不再自动建档，只记录到待注册列表；管理员审核后入网。
仪表盘和设备列表只统计已注册设备。
"""
import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import func, select

from app.main import app
from app.models import Tenant, User, Device, Zone, DeviceData
from app.models.models import PendingDevice
from app.mqtt.handlers import MQTTMessageHandler
from app.services.auth import create_access_token
from app.services.version_detector import VersionDetector


class _SessionFactory:
    """把测试会话包装成 handler 使用的异步上下文管理器工厂"""

    def __init__(self, session):
        self.session = session

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.session

    async def __aexit__(self, *args):
        return False


def _make_handler(db_session, monkeypatch):
    mqtt_mock = MagicMock()
    mqtt_mock.publish.return_value = True
    monkeypatch.setattr("app.mqtt.handlers.get_mqtt_client", lambda: mqtt_mock)

    # 版本检测器（Redis 用 mock）
    redis_mock = AsyncMock()
    redis_mock.get = AsyncMock(return_value=None)
    detector = VersionDetector(redis_mock)
    monkeypatch.setattr("app.mqtt.handlers.get_version_detector", lambda: detector)

    handler = MQTTMessageHandler(_SessionFactory(db_session))
    handler.realtime_push = MagicMock()
    handler.realtime_push.push_device_status = AsyncMock()
    handler.realtime_push.push_device_data = AsyncMock()
    return handler, mqtt_mock


def _published(mqtt_mock, action: str) -> list:
    return [call for call in mqtt_mock.publish.call_args_list if call[0][0].endswith(f"/{action}")]


class TestUnknownDeviceHandling:
    """未知设备上线处理"""

    @pytest.mark.asyncio
    async def test_unknown_device_login_only_creates_pending(self, db_session, monkeypatch):
        """未知设备 login：只记录待注册，不创建正式设备"""
        handler, mqtt_mock = _make_handler(db_session, monkeypatch)

        await handler.handle_login("864317089999001", json.dumps({"mid": 1}), "login")

        devices = (await db_session.execute(select(func.count(Device.id)))).scalar()
        assert devices == 0
        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.device_id == "864317089999001"
        assert pending.status == "pending"
        assert pending.message_count == 1
        assert pending.last_message_type == "login"
        # 仍然发送 getparam 探测版本
        assert len(_published(mqtt_mock, "getparam")) == 1

    @pytest.mark.asyncio
    async def test_unknown_device_datas_only_creates_pending_and_replies(self, db_session, monkeypatch):
        """未知设备 datas：只记录待注册，不存时序数据，但照常回复"""
        handler, mqtt_mock = _make_handler(db_session, monkeypatch)
        payload = json.dumps({"mid": 2, "data": {"temp": 25.0, "humi": 40.0, "airstate": 1, "current": 500}})

        await handler.handle_datas("864317089999002", payload, "datas")

        assert (await db_session.execute(select(func.count(Device.id)))).scalar() == 0
        assert (await db_session.execute(select(func.count(DeviceData.id)))).scalar() == 0
        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.device_id == "864317089999002"
        assert pending.last_message_type == "datas"
        replies = _published(mqtt_mock, "datas_reply")
        assert len(replies) == 1
        assert json.loads(replies[0][0][1])["code"] == 200

    @pytest.mark.asyncio
    async def test_unknown_device_message_count_increments(self, db_session, monkeypatch):
        """同一未知设备多次上报只更新一条待注册记录"""
        handler, _ = _make_handler(db_session, monkeypatch)

        await handler.handle_login("864317089999003", json.dumps({"mid": 1}), "login")
        await handler.handle_datas("864317089999003", json.dumps({"mid": 2, "data": {}}), "datas")
        await handler.handle_datas("864317089999003", json.dumps({"mid": 3, "data": {}}), "datas")

        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.message_count == 3
        assert pending.last_message_type == "datas"

    @pytest.mark.asyncio
    async def test_unknown_device_getparam_reply_stores_params(self, db_session, monkeypatch):
        """未知设备的参数回复记录到待注册列表"""
        handler, _ = _make_handler(db_session, monkeypatch)
        params = {"101": 1, "102": 26.0, "108": 11, "109": 4, "Ver": 20, "Sim": "89860325402008725886"}
        payload = json.dumps({"data": params})

        await handler.handle_getparam_reply("864317089999004", payload, "getparam_reply")

        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.params["Sim"] == "89860325402008725886"
        assert pending.protocol_version == "V20"
        assert (await db_session.execute(select(func.count(Device.id)))).scalar() == 0

    @pytest.mark.asyncio
    async def test_unknown_device_parameter_stores_params(self, db_session, monkeypatch):
        """未知设备主动上报参数也记录到待注册列表"""
        handler, mqtt_mock = _make_handler(db_session, monkeypatch)
        payload = json.dumps({"mid": 3, "data": {"101": 1, "Ver": 12}})

        await handler.handle_parameter("864317089999005", payload, "parameter")

        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.params == {"101": 1, "Ver": 12}
        assert len(_published(mqtt_mock, "parameter_reply")) == 1

    @pytest.mark.asyncio
    async def test_registered_device_datas_unchanged(self, db_session, monkeypatch):
        """已注册设备的处理逻辑不变：存数据、更新在线状态"""
        tenant = Tenant(name="租户", code="pending_registered")
        db_session.add(tenant)
        await db_session.commit()
        await db_session.refresh(tenant)
        device = Device(tenant_id=tenant.id, device_id="864317089999006", name="已注册设备")
        db_session.add(device)
        await db_session.commit()

        handler, mqtt_mock = _make_handler(db_session, monkeypatch)
        payload = json.dumps({"mid": 2, "data": {"temp": 25.0, "humi": 40.0, "airstate": 1, "current": 500}})

        await handler.handle_datas("864317089999006", payload, "datas")

        assert (await db_session.execute(select(func.count(PendingDevice.id)))).scalar() == 0
        data = (await db_session.execute(select(DeviceData))).scalar_one()
        assert data.device_id == "864317089999006"
        assert data.tenant_id == tenant.id
        assert data.current == 0.5
        await db_session.refresh(device)
        assert device.is_online is True
        assert len(_published(mqtt_mock, "datas_reply")) == 1

    @pytest.mark.asyncio
    async def test_rejected_device_stays_rejected(self, db_session, monkeypatch):
        """已忽略的设备再次上报不会回到待注册"""
        db_session.add(PendingDevice(
            device_id="864317089999007",
            status="rejected",
            first_seen_at=datetime.now(UTC),
            last_seen_at=datetime.now(UTC),
            message_count=1,
        ))
        await db_session.commit()

        handler, mqtt_mock = _make_handler(db_session, monkeypatch)
        await handler.handle_datas("864317089999007", json.dumps({"mid": 2, "data": {}}), "datas")

        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.status == "rejected"
        assert pending.message_count == 1
        # 仍然回复设备
        assert len(_published(mqtt_mock, "datas_reply")) == 1

    @pytest.mark.asyncio
    async def test_approved_without_device_returns_to_pending(self, db_session, monkeypatch):
        """已批准但设备已被删除的记录，重新变为待注册"""
        db_session.add(PendingDevice(
            device_id="864317089999008",
            status="approved",
            first_seen_at=datetime.now(UTC),
            last_seen_at=datetime.now(UTC),
            message_count=1,
        ))
        await db_session.commit()

        handler, _ = _make_handler(db_session, monkeypatch)
        await handler.handle_login("864317089999008", json.dumps({"mid": 1}), "login")

        pending = (await db_session.execute(select(PendingDevice))).scalar_one()
        assert pending.status == "pending"
        assert pending.message_count == 2

    @pytest.mark.asyncio
    async def test_ctr_reply_from_unknown_device_ignored(self, db_session, monkeypatch):
        """未知设备的控制回复不产生任何记录"""
        handler, _ = _make_handler(db_session, monkeypatch)

        await handler.handle_ctr_reply("864317089999009", json.dumps({"code": 200}), "ctr_reply")

        assert (await db_session.execute(select(func.count(PendingDevice.id)))).scalar() == 0
        assert (await db_session.execute(select(func.count(Device.id)))).scalar() == 0


class TestPendingDeviceAPI:
    """待注册设备 API"""

    async def _create_test_data(self, db_session):
        tenant_default = Tenant(name="默认租户", code="default_pending")
        tenant1 = Tenant(name="景德镇电信", code="jdz_pending")
        tenant2 = Tenant(name="上饶电信", code="sr_pending")
        db_session.add_all([tenant_default, tenant1, tenant2])
        await db_session.commit()
        for t in (tenant_default, tenant1, tenant2):
            await db_session.refresh(t)

        sysadmin = User(tenant_id=tenant_default.id, username="sysadmin_pending", password_hash="hash", role="admin", is_active=True, is_system_admin=True)
        admin1 = User(tenant_id=tenant1.id, username="admin1_pending", password_hash="hash", role="admin", is_active=True)
        operator1 = User(tenant_id=tenant1.id, username="operator1_pending", password_hash="hash", role="operator", is_active=True)
        db_session.add_all([sysadmin, admin1, operator1])
        await db_session.commit()
        for u in (sysadmin, admin1, operator1):
            await db_session.refresh(u)

        zone1 = Zone(tenant_id=tenant1.id, name="景德镇分区")
        zone2 = Zone(tenant_id=tenant2.id, name="上饶分区")
        db_session.add_all([zone1, zone2])
        await db_session.commit()
        await db_session.refresh(zone1)
        await db_session.refresh(zone2)

        now = datetime.now(UTC)
        pending1 = PendingDevice(device_id="864317088000001", status="pending", first_seen_at=now, last_seen_at=now, message_count=2, last_message_type="datas")
        pending2 = PendingDevice(device_id="864317088000002", status="pending", first_seen_at=now, last_seen_at=now, message_count=1, last_message_type="login", params={"Ver": 20, "Sim": "8986"}, protocol_version="V20")
        pending3 = PendingDevice(device_id="864317088000003", status="rejected", first_seen_at=now, last_seen_at=now, message_count=1)
        db_session.add_all([pending1, pending2, pending3])
        await db_session.commit()
        for p in (pending1, pending2, pending3):
            await db_session.refresh(p)

        return {
            "tenant1": tenant1,
            "tenant2": tenant2,
            "sysadmin": sysadmin,
            "admin1": admin1,
            "operator1": operator1,
            "zone1": zone1,
            "zone2": zone2,
            "pending1": pending1,
            "pending2": pending2,
            "pending3": pending3,
        }

    def _headers(self, user: User) -> dict:
        token = create_access_token(data={"sub": user.username, "tenant_id": user.tenant_id})
        return {"Authorization": f"Bearer {token}"}

    def _client(self, test_app):
        return AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test")

    @pytest.mark.asyncio
    async def test_only_system_admin_can_list(self, db_session, test_app):
        """只有系统管理员可以查看待注册设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            sysadmin = await client.get("/api/pending-devices", headers=self._headers(data["sysadmin"]))
            tenant_admin = await client.get("/api/pending-devices", headers=self._headers(data["admin1"]))
            operator = await client.get("/api/pending-devices", headers=self._headers(data["operator1"]))

        assert sysadmin.status_code == 200
        result = sysadmin.json()
        assert result["total"] == 2
        assert {item["device_id"] for item in result["items"]} == {"864317088000001", "864317088000002"}
        assert tenant_admin.status_code == 403
        assert operator.status_code == 403

    @pytest.mark.asyncio
    async def test_list_filter_by_status(self, db_session, test_app):
        """按状态过滤"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            rejected = await client.get(
                "/api/pending-devices",
                params={"status": "rejected"},
                headers=self._headers(data["sysadmin"])
            )

        assert rejected.status_code == 200
        assert {item["device_id"] for item in rejected.json()["items"]} == {"864317088000003"}

    @pytest.mark.asyncio
    async def test_count(self, db_session, test_app):
        """待注册数量"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.get("/api/pending-devices/count", headers=self._headers(data["sysadmin"]))

        assert response.status_code == 200
        assert response.json()["pending"] == 2

    @pytest.mark.asyncio
    async def test_approve_creates_device_in_zone_tenant(self, db_session, test_app):
        """批准后设备归入分区所属租户，并带入已探测到的参数"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending2'].id}/approve",
                json={"zone_id": data["zone2"].id, "name": "上饶1号机"},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 200
        result = response.json()
        assert result["device"]["name"] == "上饶1号机"
        assert result["device"]["tenant_id"] == data["tenant2"].id
        assert result["device"]["zone_id"] == data["zone2"].id
        assert result["device"]["protocol_version"] == "V20"
        assert result["device"]["sim_card"] == "8986"

        await db_session.refresh(data["pending2"])
        assert data["pending2"].status == "approved"
        assert data["pending2"].reviewed_by == data["sysadmin"].id
        assert data["pending2"].created_device_id == result["device"]["id"]

    @pytest.mark.asyncio
    async def test_approve_uses_default_name(self, db_session, test_app):
        """不指定名称时使用默认名称"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending1'].id}/approve",
                json={"zone_id": data["zone1"].id},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 200
        assert response.json()["device"]["name"] == "设备_000001"
        assert response.json()["device"]["protocol_version"] == "V10"

    @pytest.mark.asyncio
    async def test_approve_rejects_unknown_zone(self, db_session, test_app):
        """分区不存在时返回 404"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending1'].id}/approve",
                json={"zone_id": 9999},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_approve_rejects_already_registered_imei(self, db_session, test_app):
        """IMEI 已注册时返回 400"""
        data = await self._create_test_data(db_session)
        db_session.add(Device(tenant_id=data["tenant1"].id, device_id="864317088000001", name="已存在"))
        await db_session.commit()

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending1'].id}/approve",
                json={"zone_id": data["zone1"].id},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_approve_rejects_non_pending_record(self, db_session, test_app):
        """已处理的记录不能再次批准"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending3'].id}/approve",
                json={"zone_id": data["zone1"].id},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_batch_approve(self, db_session, test_app):
        """批量批准"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                "/api/pending-devices/batch-approve",
                json={"ids": [data["pending1"].id, data["pending2"].id, data["pending3"].id], "zone_id": data["zone2"].id},
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 200
        result = response.json()
        assert result["success_count"] == 2
        assert result["failed_count"] == 1
        devices = (await db_session.execute(select(Device))).scalars().all()
        assert {d.device_id for d in devices} == {"864317088000001", "864317088000002"}
        assert all(d.tenant_id == data["tenant2"].id for d in devices)

    @pytest.mark.asyncio
    async def test_reject(self, db_session, test_app):
        """忽略待注册设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending1'].id}/reject",
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 200
        await db_session.refresh(data["pending1"])
        assert data["pending1"].status == "rejected"
        assert (await db_session.execute(select(func.count(Device.id)))).scalar() == 0

    @pytest.mark.asyncio
    async def test_delete_record(self, db_session, test_app):
        """删除记录后，设备再次上报会重新进入待注册"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.delete(
                f"/api/pending-devices/{data['pending3'].id}",
                headers=self._headers(data["sysadmin"])
            )

        assert response.status_code == 200
        assert (await db_session.execute(select(func.count(PendingDevice.id)))).scalar() == 2

    @pytest.mark.asyncio
    async def test_tenant_admin_cannot_approve(self, db_session, test_app):
        """租户管理员不能批准待注册设备"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending1'].id}/approve",
                json={"zone_id": data["zone1"].id},
                headers=self._headers(data["admin1"])
            )

        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_approved_device_receives_data(self, db_session, test_app, monkeypatch):
        """批准后的设备后续上报正常入库"""
        data = await self._create_test_data(db_session)

        async with self._client(test_app) as client:
            response = await client.post(
                f"/api/pending-devices/{data['pending1'].id}/approve",
                json={"zone_id": data["zone2"].id},
                headers=self._headers(data["sysadmin"])
            )
        assert response.status_code == 200

        handler, _ = _make_handler(db_session, monkeypatch)
        await handler.handle_datas("864317088000001", json.dumps({"mid": 5, "data": {"temp": 20.0}}), "datas")

        stored = (await db_session.execute(select(DeviceData))).scalar_one()
        assert stored.device_id == "864317088000001"
        assert stored.tenant_id == data["tenant2"].id
