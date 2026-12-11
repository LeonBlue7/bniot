"""
MQTT 消息处理器
处理设备上报的各类消息，并实时推送到 WebSocket 客户端

设备注册规则：
- 已注册设备（devices 表中存在）：正常处理并入库
- 未注册设备：只记录到待注册列表（pending_devices），不创建正式设备、不存时序数据；
  消息照常回复，避免设备反复重试。系统管理员审核通过后才会成为正式设备。
"""
import json
from collections.abc import Callable
from datetime import UTC, datetime

from loguru import logger
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Device, DeviceData, PendingDevice
from app.mqtt.client import get_mqtt_client
from app.services import ProtocolParserRegistry, get_version_detector
from app.services.realtime_push import get_realtime_push_service


class MQTTMessageHandler:
    """MQTT 消息处理器"""

    def __init__(self, db_session_factory: Callable):
        self.db_session_factory = db_session_factory
        self.realtime_push = get_realtime_push_service()

    async def handle_login(self, device_id: str, payload: str, action: str):
        """
        处理设备上线消息

        未注册设备只记录到待注册列表。
        收到 login 后主动发送 getparam 探测版本
        """
        try:
            data = json.loads(payload)
            logger.info(f"设备上线: {device_id}, data: {data}")

            async with self.db_session_factory() as db:
                device = await self._get_device(db, device_id)

                if device is None:
                    # 未注册设备：只记录待注册
                    await self._record_pending(db, device_id, "login")
                else:
                    # 更新设备在线状态
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    await db.commit()

                    # 推送设备状态变化到 WebSocket
                    await self.realtime_push.push_device_status(
                        device_id, device.tenant_id, is_online=True, db=db
                    )

            # 主动发送 getparam 探测版本
            await self._send_getparam(device_id)
            logger.info(f"已发送 getparam 命令到设备: {device_id}")

        except Exception as e:
            logger.exception(f"处理设备上线消息失败: {e}")

    async def handle_datas(self, device_id: str, payload: str, action: str):
        """处理设备数据上送"""
        try:
            data = json.loads(payload)
            mid = data.get("mid")
            msg_data = data.get("data", {})
            data.get("timestamp")

            logger.debug(f"设备数据上送: {device_id}, temp: {msg_data.get('temp')}")

            async with self.db_session_factory() as db:
                device = await self._get_device(db, device_id)

                if device is None:
                    # 未注册设备：只记录待注册，不存时序数据
                    await self._record_pending(db, device_id, "datas")
                else:
                    # 保存数据到时序表（电流值从mA转换为A）
                    raw_current = msg_data.get("current")
                    device_data = DeviceData(
                        device_id=device_id,
                        tenant_id=device.tenant_id,
                        temp=msg_data.get("temp"),
                        humi=msg_data.get("humi"),
                        airstate=msg_data.get("airstate"),
                        current=raw_current / 1000.0 if raw_current else None,
                        csq=msg_data.get("csq"),
                        air_err=msg_data.get("air_err"),
                        alarmtemp=msg_data.get("alarmtemp"),
                        alarmhumi=msg_data.get("alarmhumi"),
                    )
                    db.add(device_data)

                    # 更新设备状态（在线状态和最后通信时间）
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    await db.commit()

                    # 推送实时数据到 WebSocket
                    await self.realtime_push.push_device_data(
                        device_id, device.tenant_id, msg_data, db=db
                    )

            # 发送回复（已注册和未注册设备都回复，避免设备重试）
            await self._send_reply(device_id, "datas_reply", mid, 200)

        except Exception as e:
            logger.exception(f"处理数据上送消息失败: {e}")

    async def handle_getparam_reply(self, device_id: str, payload: str, action: str):
        """
        处理参数查询回复

        这是版本探测的关键消息
        """
        try:
            data = json.loads(payload)
            param_data = data.get("data", {})

            logger.info(f"收到参数回复: {device_id}")

            # 检测版本
            version_detector = get_version_detector()
            version = await version_detector.detect_version(device_id, param_data)

            # 使用对应版本的解析器解析参数
            parser = ProtocolParserRegistry.get_parser(version)
            parser.parse_parameter(param_data)

            # 更新数据库
            async with self.db_session_factory() as db:
                device = await self._get_device(db, device_id)
                if device:
                    device.protocol_version = version
                    device.settings = param_data
                    device.sim_card = param_data.get("Sim")
                    device.firmware_version = str(param_data.get("Ver", ""))
                    # 更新在线状态和最后通信时间
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    await db.commit()
                else:
                    # 未注册设备：参数记录到待注册列表
                    await self._record_pending(
                        db, device_id, "getparam_reply", params=param_data, protocol_version=version
                    )

            logger.info(f"设备 {device_id} 版本: {version}, 参数已更新")

        except Exception as e:
            logger.exception(f"处理参数回复消息失败: {e}")

    async def handle_parameter(self, device_id: str, payload: str, action: str):
        """处理设备主动上报参数"""
        try:
            data = json.loads(payload)
            mid = data.get("mid")
            param_data = data.get("data", {})

            logger.info(f"设备上报参数: {device_id}")

            # 检测版本（如果缓存中没有）
            version_detector = get_version_detector()
            version = await version_detector.get_version(device_id)
            if not version:
                version = await version_detector.detect_version(device_id, param_data)

            # 更新数据库
            async with self.db_session_factory() as db:
                device = await self._get_device(db, device_id)
                if device:
                    device.protocol_version = version
                    device.settings = param_data
                    # 更新在线状态和最后通信时间
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    await db.commit()
                else:
                    # 未注册设备：参数记录到待注册列表
                    await self._record_pending(
                        db, device_id, "parameter", params=param_data, protocol_version=version
                    )

            # 发送回复
            await self._send_reply(device_id, "parameter_reply", mid, 200)

        except Exception as e:
            logger.exception(f"处理参数上报消息失败: {e}")

    async def handle_ctr_reply(self, device_id: str, payload: str, action: str):
        """处理远程控制回复"""
        try:
            data = json.loads(payload)
            code = data.get("code")

            logger.info(f"远程控制回复: {device_id}, code: {code}")

            # 更新设备最后通信时间
            async with self.db_session_factory() as db:
                device = await self._get_device(db, device_id)
                if device:
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    await db.commit()
                else:
                    logger.debug(f"未注册设备的控制回复，已忽略: {device_id}")

        except Exception as e:
            logger.exception(f"处理控制回复消息失败: {e}")

    async def handle_set_reply(self, device_id: str, payload: str, action: str):
        """处理设置参数回复"""
        try:
            data = json.loads(payload)
            code = data.get("code")

            logger.info(f"设置参数回复: {device_id}, code: {code}")

            # 更新设备最后通信时间
            async with self.db_session_factory() as db:
                device = await self._get_device(db, device_id)
                if device:
                    device.is_online = True
                    device.last_seen_at = datetime.now(UTC)
                    await db.commit()
                else:
                    logger.debug(f"未注册设备的设置回复，已忽略: {device_id}")

        except Exception as e:
            logger.exception(f"处理设置回复消息失败: {e}")

    # ============ 辅助方法 ============

    async def _get_device(self, db: AsyncSession, device_id: str) -> Device | None:
        """获取已注册设备"""
        result = await db.execute(
            select(Device).where(Device.device_id == device_id)
        )
        return result.scalar_one_or_none()

    async def _record_pending(
        self,
        db: AsyncSession,
        device_id: str,
        message_type: str,
        params: dict | None = None,
        protocol_version: str | None = None
    ) -> None:
        """
        记录未注册设备的上线消息（不创建正式设备）

        - 新设备：新增一条待注册记录
        - 待注册：更新计数、最后上报时间和参数
        - 已忽略（rejected）：保持不变
        - 已批准但设备已不存在：退回待注册
        """
        now = datetime.now(UTC)
        result = await db.execute(
            select(PendingDevice).where(PendingDevice.device_id == device_id)
        )
        pending = result.scalar_one_or_none()

        if pending is None:
            pending = PendingDevice(
                device_id=device_id,
                status="pending",
                first_seen_at=now,
                last_seen_at=now,
                message_count=1,
                last_message_type=message_type,
                protocol_version=protocol_version,
                params=params or {},
            )
            db.add(pending)
            logger.info(f"发现未注册设备，已加入待注册列表: {device_id}")
        elif pending.status == "rejected":
            return
        else:
            if pending.status == "approved":
                logger.warning(f"已批准但设备不存在，退回待注册: {device_id}")
                pending.status = "pending"
                pending.reviewed_by = None
                pending.reviewed_at = None
                pending.created_device_id = None
            pending.last_seen_at = now
            pending.message_count = (pending.message_count or 0) + 1
            pending.last_message_type = message_type
            if params:
                pending.params = params
            if protocol_version:
                pending.protocol_version = protocol_version

        try:
            await db.commit()
        except IntegrityError:
            # 并发消息同时插入同一 IMEI；下一条消息会更新记录
            await db.rollback()
            logger.warning(f"待注册记录并发写入冲突，已忽略: {device_id}")

    async def _send_getparam(self, device_id: str):
        """发送参数查询命令"""
        topic = f"/down/{device_id}/getparam"
        payload = json.dumps({"timestamp": str(int(datetime.now().timestamp()))})
        get_mqtt_client().publish(topic, payload)

    async def _send_reply(self, device_id: str, action: str, mid: int | None, code: int):
        """发送回复消息"""
        topic = f"/down/{device_id}/{action}"
        payload = json.dumps({
            "mid": mid,
            "code": code,
            "timestamp": str(int(datetime.now().timestamp()))
        })
        get_mqtt_client().publish(topic, payload)


def init_message_handlers(db_session_factory: Callable):
    """初始化消息处理器"""
    handler = MQTTMessageHandler(db_session_factory)
    mqtt = get_mqtt_client()

    # 注册消息处理器
    mqtt.register_handler("login", handler.handle_login)
    mqtt.register_handler("datas", handler.handle_datas)
    mqtt.register_handler("getparam_reply", handler.handle_getparam_reply)
    mqtt.register_handler("parameter", handler.handle_parameter)
    mqtt.register_handler("ctr_reply", handler.handle_ctr_reply)
    mqtt.register_handler("set_reply", handler.handle_set_reply)

    logger.info("MQTT 消息处理器已初始化")
    return handler
