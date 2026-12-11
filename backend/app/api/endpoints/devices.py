"""
设备 API 端点
使用新的权限系统进行访问控制
包含基于分区授权的设备访问过滤

注意：批量操作路由必须在/{device_id}路由之前定义，否则batch会被当作device_id处理
"""
import json
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import outerjoin, selectinload

from app.core.database import get_db
from app.models import Alarm, Device, DeviceData, Tenant, User, Zone
from app.mqtt import get_mqtt_client
from app.schemas import (
    BatchControlRequest,
    BatchDeleteRequest,
    BatchMoveZoneRequest,
    BatchOperationResponse,
    BatchSetParamRequest,
    DashboardStats,
    DeviceCreate,
    DeviceDetailResponse,
    DeviceEventsResponse,
    DeviceListItemResponse,
    DeviceListResponse,
    DeviceParamsResponse,
    DeviceResponse,
    DeviceRuntimeResponse,
    DeviceUpdate,
    Message,
    SetParamRequest,
    SetParamResponse,
)
from app.services.auth import get_current_user
from app.services.device_permission import DevicePermissionService
from app.services.permissions import Permission, require_permission
from app.services.operation_log import OperationLogService, ActionType, ResourceType
from app.services.runtime import RuntimeService

router = APIRouter()
logger = logging.getLogger(__name__)


def _is_operable(user: User, device: Device) -> bool:
    """是否可操作该设备：设备属于本租户，或当前用户是系统管理员

    跨租户授权只用于查看，被授权租户不能操作其他租户的设备。
    """
    return user.is_system_admin or device.tenant_id == user.tenant_id


def _ensure_operable(user: User, device: Device) -> None:
    if not _is_operable(user, device):
        raise HTTPException(status_code=403, detail="无权操作其他租户的设备")


# ============ 统计和列表（无路径参数） ============

@router.get("/stats", response_model=DashboardStats)
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """获取仪表盘统计数据

    统计范围与设备列表一致，由 DevicePermissionService 的可见性规则决定：
    - 系统管理员：全部设备
    - 其他用户：本租户的设备 + 被授权给本租户的分区的设备

    只统计已注册设备，待注册设备（pending_devices）不计入。
    """
    permission = DevicePermissionService(db)
    device_conditions = await permission.conditions(current_user)

    # 设备统计
    total_result = await db.execute(
        select(func.count(Device.id)).where(*device_conditions)
    )
    total_devices = total_result.scalar() or 0

    online_result = await db.execute(
        select(func.count(Device.id)).where(*device_conditions, Device.is_online)
    )
    online_devices = online_result.scalar() or 0

    # 告警统计：只统计可见设备的告警；系统管理员统计全部告警
    if current_user.is_system_admin:
        alarm_conditions = []
    else:
        visible_device_ids = await permission.visible_device_ids_subquery(current_user)
        alarm_conditions = [Alarm.device_id.in_(visible_device_ids)]

    total_alarms_result = await db.execute(
        select(func.count(Alarm.id)).where(*alarm_conditions)
    )
    total_alarms = total_alarms_result.scalar() or 0

    unresolved_alarms_result = await db.execute(
        select(func.count(Alarm.id)).where(*alarm_conditions, Alarm.is_resolved == False)
    )
    unresolved_alarms = unresolved_alarms_result.scalar() or 0

    return DashboardStats(
        total_devices=total_devices,
        online_devices=online_devices,
        offline_devices=total_devices - online_devices,
        total_alarms=total_alarms,
        unresolved_alarms=unresolved_alarms
    )


@router.get("", response_model=DeviceListResponse)
async def list_devices(
    zone_id: int | None = None,
    is_online: bool | None = None,
    keyword: str | None = None,
    protocol_version: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """获取设备列表，包含实时数据和分区信息

    可见性由 DevicePermissionService 决定：
    - 系统管理员：全部设备
    - 其他用户：本租户的设备 + 被授权给本租户的分区的设备
    """
    # 处理空字符串 keyword（前端可能传递 keyword=""）
    if keyword == "":
        keyword = None

    permission = DevicePermissionService(db)
    visibility_conditions = await permission.conditions(current_user)
    visible_device_ids = await permission.visible_device_ids_subquery(current_user)

    # 使用 DISTINCT ON 获取每个设备的最新数据（PostgreSQL 特有）
    # 先按 device_id 分组，取时间最新的那条记录
    latest_data_query = (
        select(
            DeviceData.device_id,
            DeviceData.temp,
            DeviceData.humi,
            DeviceData.alarmtemp,
            DeviceData.time
        )
        .where(DeviceData.device_id.in_(visible_device_ids))
        .distinct(DeviceData.device_id)
        .order_by(DeviceData.device_id, DeviceData.time.desc())
        .subquery()
    )

    # 基础查询条件（用于计数和查询）：可见性条件 + 筛选条件
    base_conditions = [*visibility_conditions]

    # 按指定分区过滤（只能缩小范围，不能绕过可见性）
    if zone_id is not None:
        base_conditions.append(Device.zone_id == zone_id)

    if is_online is not None:
        base_conditions.append(Device.is_online == is_online)
    if protocol_version:
        base_conditions.append(Device.protocol_version == protocol_version)

    # 查询总数
    if keyword:
        # 关键字搜索需要 JOIN Zone
        count_query = (
            select(func.count(Device.id))
            .join(Zone, Device.zone_id == Zone.id, isouter=True)
            .where(and_(*base_conditions))
            .where(
                (Device.name.ilike(f"%{keyword}%")) |
                (Device.device_id.ilike(f"%{keyword}%")) |
                (Device.sim_card.ilike(f"%{keyword}%")) |
                (Device.firmware_version.ilike(f"%{keyword}%")) |
                (Zone.name.ilike(f"%{keyword}%"))
            )
        )
    else:
        count_query = select(func.count(Device.id)).where(and_(*base_conditions))
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # 数据查询 - 使用 join() 方法 + isouter=True 构建 LEFT JOIN
    query = (
        select(
            Device.id,
            Device.tenant_id,
            Device.device_id,
            Device.name,
            Device.zone_id,
            Device.protocol_version,
            Device.is_online,
            Device.last_seen_at,
            Device.created_at,
            Zone.name.label("zone_name"),
            latest_data_query.c.temp,
            latest_data_query.c.humi,
            latest_data_query.c.alarmtemp,
        )
        .join(Zone, Device.zone_id == Zone.id, isouter=True)
        .join(latest_data_query, Device.device_id == latest_data_query.c.device_id, isouter=True)
        .where(and_(*base_conditions))
    )

    if keyword:
        query = query.where(
            (Device.name.ilike(f"%{keyword}%")) |
            (Device.device_id.ilike(f"%{keyword}%")) |
            (Device.sim_card.ilike(f"%{keyword}%")) |
            (Device.firmware_version.ilike(f"%{keyword}%")) |
            (Zone.name.ilike(f"%{keyword}%"))
        )

    query = query.offset(skip).limit(limit).order_by(Device.id.desc())
    result = await db.execute(query)

    # 将结果转换为DeviceListItemResponse格式
    rows = result.all()
    devices = []
    for row in rows:
        devices.append({
            "id": row.id,
            "tenant_id": row.tenant_id,
            "device_id": row.device_id,
            "name": row.name,
            "zone_id": row.zone_id,
            "protocol_version": row.protocol_version,
            "temp": row.temp,
            "humi": row.humi,
            "alarmtemp": row.alarmtemp,
            "zone_name": row.zone_name,
            "is_online": row.is_online,
            "last_seen_at": row.last_seen_at,
            "created_at": row.created_at,
        })
    return DeviceListResponse(
        items=devices,
        total=total,
        skip=skip,
        limit=limit
    )


@router.post("", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def create_device(
    device_in: DeviceCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_CREATE))
):
    """创建设备

    设备归属租户：普通用户固定为本租户（忽略请求中的 tenant_id）；
    系统管理员可以通过 tenant_id 指定租户。
    分区必须属于设备所属租户。
    """
    # 检查 device_id 是否已存在（跨租户检查）
    result = await db.execute(
        select(Device).where(Device.device_id == device_in.device_id)
    )
    existing_device = result.scalar_one_or_none()
    if existing_device:
        # 区分错误信息：同一租户 vs 其他租户
        if existing_device.tenant_id == current_user.tenant_id:
            raise HTTPException(status_code=400, detail="设备ID已存在")
        else:
            raise HTTPException(
                status_code=400,
                detail="设备ID已被其他租户使用，请联系管理员处理"
            )

    # 确定设备所属租户
    if current_user.is_system_admin and device_in.tenant_id is not None:
        tenant_id = device_in.tenant_id
        tenant_result = await db.execute(select(Tenant).where(Tenant.id == tenant_id))
        if not tenant_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="租户不存在")
    else:
        tenant_id = current_user.tenant_id

    # 分区必须属于设备所属租户
    if device_in.zone_id is not None:
        zone_result = await db.execute(select(Zone).where(Zone.id == device_in.zone_id))
        zone = zone_result.scalar_one_or_none()
        if not zone or zone.tenant_id != tenant_id:
            raise HTTPException(status_code=400, detail="分区不存在或不属于设备所属租户")

    device = Device(
        tenant_id=tenant_id,
        device_id=device_in.device_id,
        name=device_in.name,
        zone_id=device_in.zone_id,
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return device


# ============ 批量操作（必须在/{device_id}之前） ============

@router.post("/batch/control", response_model=BatchOperationResponse)
async def batch_control_devices(
    request: Request,
    batch_req: BatchControlRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_CONTROL))
):
    """
    批量控制设备（开机/关机）

    只对当前用户可见且可操作的设备发送控制命令（跨租户授权的设备只读）。
    """
    log_service = OperationLogService()
    success_count = 0
    failed_details = []
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)

    for device_id in batch_req.device_ids:
        result = await db.execute(
            select(Device).where(
                Device.id == device_id,
                *visibility_conditions
            )
        )
        device = result.scalar_one_or_none()

        if not device:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备不存在或无权访问"
            })
            continue

        if not _is_operable(current_user, device):
            failed_details.append({
                "device_id": device_id,
                "reason": "无权操作其他租户的设备"
            })
            continue

        topic = f"/down/{device.device_id}/ctr"
        payload = json.dumps({
            "airstate": batch_req.airstate,
            "timestamp": str(int(datetime.now().timestamp()))
        })

        mqtt = get_mqtt_client()
        if mqtt.publish(topic, payload):
            success_count += 1
        else:
            failed_details.append({
                "device_id": device_id,
                "reason": "MQTT发送失败"
            })

    await log_service.log(
        db,
        user=current_user,
        action=ActionType.DEVICE_BATCH_CONTROL,
        resource_type=ResourceType.DEVICE,
        details={
            "device_ids": batch_req.device_ids,
            "airstate": batch_req.airstate,
            "success_count": success_count,
            "failed_count": len(failed_details)
        },
        ip_address=request.client.host if request.client else None
    )
    await db.commit()

    return BatchOperationResponse(
        success_count=success_count,
        failed_count=len(failed_details),
        failed_details=failed_details
    )


@router.post("/batch/delete", response_model=BatchOperationResponse)
async def batch_delete_devices(
    request: Request,
    batch_req: BatchDeleteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_DELETE))
):
    """批量删除设备（只删除当前用户可见且可操作的设备）"""
    log_service = OperationLogService()
    deleted_count = 0
    failed_details = []
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)

    for device_id in batch_req.device_ids:
        result = await db.execute(
            select(Device).where(
                Device.id == device_id,
                *visibility_conditions
            )
        )
        device = result.scalar_one_or_none()

        if not device:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备不存在或无权访问"
            })
            continue

        if not _is_operable(current_user, device):
            failed_details.append({
                "device_id": device_id,
                "reason": "无权操作其他租户的设备"
            })
            continue

        await log_service.log(
            db,
            user=current_user,
            action=ActionType.DEVICE_DELETE,
            resource_type=ResourceType.DEVICE,
            resource_id=device.device_id,
            details={"name": device.name, "device_id": device.device_id},
            ip_address=request.client.host if request.client else None
        )

        await db.delete(device)
        deleted_count += 1

    await log_service.log(
        db,
        user=current_user,
        action=ActionType.DEVICE_BATCH_DELETE,
        resource_type=ResourceType.DEVICE,
        details={
            "device_ids": batch_req.device_ids,
            "deleted_count": deleted_count,
            "failed_count": len(failed_details)
        },
        ip_address=request.client.host if request.client else None
    )
    await db.commit()

    return BatchOperationResponse(
        success_count=deleted_count,
        failed_count=len(failed_details),
        failed_details=failed_details
    )


@router.post("/batch/move-zone", response_model=BatchOperationResponse)
async def batch_move_zone(
    request: Request,
    batch_req: BatchMoveZoneRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_UPDATE))
):
    """批量迁移设备分区

    只迁移当前用户可见且可操作的设备；目标分区必须属于设备所在租户。
    """
    log_service = OperationLogService()
    moved_count = 0
    failed_details = []
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)

    target_zone = None
    if batch_req.zone_id is not None:
        zone_query = select(Zone).where(Zone.id == batch_req.zone_id)
        if not current_user.is_system_admin:
            zone_query = zone_query.where(Zone.tenant_id == current_user.tenant_id)
        zone_result = await db.execute(zone_query)
        target_zone = zone_result.scalar_one_or_none()
        if not target_zone:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目标分区不存在或无权访问"
            )

    for device_id in batch_req.device_ids:
        result = await db.execute(
            select(Device).where(
                Device.id == device_id,
                *visibility_conditions
            )
        )
        device = result.scalar_one_or_none()

        if not device:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备不存在或无权访问"
            })
            continue

        if not _is_operable(current_user, device):
            failed_details.append({
                "device_id": device_id,
                "reason": "无权操作其他租户的设备"
            })
            continue

        if target_zone is not None and device.tenant_id != target_zone.tenant_id:
            failed_details.append({
                "device_id": device_id,
                "reason": "目标分区不属于设备所在租户"
            })
            continue

        old_zone_id = device.zone_id
        device.zone_id = batch_req.zone_id
        moved_count += 1

        await log_service.log(
            db,
            user=current_user,
            action="move_zone",
            resource_type=ResourceType.DEVICE,
            resource_id=device.device_id,
            details={
                "name": device.name,
                "old_zone_id": old_zone_id,
                "new_zone_id": batch_req.zone_id
            },
            ip_address=request.client.host if request.client else None
        )

    await db.commit()

    return BatchOperationResponse(
        success_count=moved_count,
        failed_count=len(failed_details),
        failed_details=failed_details
    )


@router.post("/batch/detect-version", response_model=BatchOperationResponse)
async def batch_detect_version(
    request: Request,
    batch_req: BatchDeleteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_CONTROL))
):
    """
    批量触发设备版本检测

    发送 getparam 命令到指定在线设备，触发协议版本重新检测
    离线设备无法触发检测；跨租户授权的设备只读，不会下发命令
    """
    log_service = OperationLogService()
    success_count = 0
    failed_details = []
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)

    mqtt = get_mqtt_client()

    for device_id in batch_req.device_ids:
        result = await db.execute(
            select(Device).where(
                Device.id == device_id,
                *visibility_conditions
            )
        )
        device = result.scalar_one_or_none()

        if not device:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备不存在或无权访问"
            })
            continue

        if not _is_operable(current_user, device):
            failed_details.append({
                "device_id": device_id,
                "reason": "无权操作其他租户的设备"
            })
            continue

        if not device.is_online:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备离线，无法触发检测"
            })
            continue

        # 发送 getparam 命令触发版本检测
        topic = f"/down/{device.device_id}/getparam"
        payload = json.dumps({"timestamp": str(int(datetime.now(UTC).timestamp()))})

        if mqtt.publish(topic, payload):
            success_count += 1
        else:
            failed_details.append({
                "device_id": device_id,
                "reason": "MQTT发送失败"
            })

    await log_service.log(
        db,
        user=current_user,
        action=ActionType.DEVICE_BATCH_CONTROL,
        resource_type=ResourceType.DEVICE,
        details={
            "device_ids": batch_req.device_ids,
            "operation": "detect_version",
            "success_count": success_count,
            "failed_count": len(failed_details)
        },
        ip_address=request.client.host if request.client else None
    )
    await db.commit()

    return BatchOperationResponse(
        success_count=success_count,
        failed_count=len(failed_details),
        failed_details=failed_details
    )


# ============ 单设备操作（带路径参数） ============

@router.get("/{device_id}", response_model=DeviceDetailResponse)
async def get_device(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """获取设备详情（包含实时数据、分区信息、运行统计）"""
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)

    # 查询设备基础信息，LEFT JOIN Zone
    query = (
        select(
            Device.id,
            Device.tenant_id,
            Device.device_id,
            Device.name,
            Device.zone_id,
            Device.protocol_version,
            Device.sim_card,
            Device.is_online,
            Device.last_seen_at,
            Device.settings,
            Device.created_at,
            Device.firmware_version,
            Zone.name.label("zone_name"),
        )
        .outerjoin(Zone, Device.zone_id == Zone.id)
        .where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    result = await db.execute(query)
    row = result.one_or_none()

    if not row:
        raise HTTPException(status_code=404, detail="设备不存在")

    # 获取最新设备数据
    latest_data_query = (
        select(DeviceData)
        .where(DeviceData.device_id == row.device_id)
        .order_by(DeviceData.time.desc())
        .limit(1)
    )
    latest_data_result = await db.execute(latest_data_query)
    latest_data = latest_data_result.scalar_one_or_none()

    # 获取运行时间统计（按设备所属租户过滤时序数据）
    runtime_service = RuntimeService(db)
    supports_runtime = await runtime_service.supports_runtime(row.device_id)

    if supports_runtime:
        today_runtime = await runtime_service.get_today_runtime(
            row.device_id, last_seen_at=row.last_seen_at
        )
        month_runtime = await runtime_service.get_month_runtime(
            row.device_id, last_seen_at=row.last_seen_at
        )
    else:
        today_runtime = None
        month_runtime = None

    # 构建响应
    response = {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "device_id": row.device_id,
        "name": row.name,
        "zone_id": row.zone_id,
        "protocol_version": row.protocol_version,
        "sim_card": row.sim_card,
        "is_online": row.is_online,
        "last_seen_at": row.last_seen_at,
        "settings": row.settings,
        "created_at": row.created_at,
        "zone_name": row.zone_name,
        "firmware_version": row.firmware_version,
        # 从最新数据获取
        "temp": latest_data.temp if latest_data else None,
        "humi": latest_data.humi if latest_data else None,
        "csq": latest_data.csq if latest_data else None,
        "alarmtemp": latest_data.alarmtemp if latest_data else None,
        "alarmhumi": latest_data.alarmhumi if latest_data else None,
        "air_err": latest_data.air_err if latest_data else None,
        "airstate": latest_data.airstate if latest_data else None,
        "current": latest_data.current / 1000.0 if latest_data and latest_data.current else None,
        # 运行时间统计
        "supports_runtime": supports_runtime,
        "today_runtime": today_runtime,
        "month_runtime": month_runtime,
    }

    return response


@router.put("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: int,
    device_in: DeviceUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_UPDATE))
):
    """更新设备

    分区必须属于设备所在租户。
    """
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    _ensure_operable(current_user, device)

    update_data = device_in.model_dump(exclude_unset=True)
    if update_data.get("zone_id") is not None:
        zone_result = await db.execute(select(Zone).where(Zone.id == update_data["zone_id"]))
        zone = zone_result.scalar_one_or_none()
        if not zone or zone.tenant_id != device.tenant_id:
            raise HTTPException(status_code=400, detail="分区不存在或不属于设备所属租户")

    for field, value in update_data.items():
        setattr(device, field, value)

    await db.commit()
    await db.refresh(device)
    return device


@router.delete("/{device_id}", response_model=Message)
async def delete_device(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_DELETE))
):
    """删除设备"""
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    _ensure_operable(current_user, device)

    await db.delete(device)
    await db.commit()
    return Message(message="设备已删除")


@router.post("/{device_id}/control", response_model=Message)
async def control_device(
    device_id: int,
    airstate: int = Query(..., ge=0, le=1, description="0关机，1开机"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_CONTROL))
):
    """远程控制设备"""
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")
    _ensure_operable(current_user, device)

    topic = f"/down/{device.device_id}/ctr"
    payload = json.dumps({
        "airstate": airstate,
        "timestamp": str(int(datetime.now().timestamp()))
    })

    mqtt = get_mqtt_client()
    if mqtt.publish(topic, payload):
        return Message(message="控制命令已发送")
    else:
        raise HTTPException(status_code=500, detail="发送控制命令失败")


@router.get("/{device_id}/data", response_model=list[dict])
async def get_device_data(
    device_id: int,
    hours: int = Query(24, ge=1, le=168, description="查询最近N小时数据"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """获取设备历史数据"""
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    start_time = datetime.now(UTC) - timedelta(hours=hours)

    data_result = await db.execute(
        select(DeviceData)
        .where(DeviceData.device_id == device.device_id)
        .where(DeviceData.time >= start_time)
        .order_by(DeviceData.time.desc())
        .limit(1000)
    )
    return [
        {
            "id": d.id,
            "time": d.time,
            "device_id": d.device_id,
            "tenant_id": d.tenant_id,
            "temp": d.temp,
            "humi": d.humi,
            "airstate": d.airstate,
            "current": d.current / 1000.0 if d.current else None,
            "csq": d.csq,
            "air_err": d.air_err,
            "alarmtemp": d.alarmtemp,
            "alarmhumi": d.alarmhumi,
        }
        for d in data_result.scalars().all()
    ]


@router.get("/{device_id}/events", response_model=DeviceEventsResponse)
async def get_device_events(
    device_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """
    获取设备开关机事件记录

    返回:
    - supported: 是否支持空调状态监控
    - message: 不支持时的提示消息
    - events: 事件列表 [{time, action, duration}]
    - total: 总数量
    - page: 当前页
    - page_size: 每页数量
    """
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    # 使用运行时间服务获取事件记录（按设备所属租户过滤时序数据）
    service = RuntimeService(db)
    events_data = await service.get_runtime_events(
        device.device_id,
        page=page,
        page_size=page_size
    )

    return events_data


@router.get("/{device_id}/runtime", response_model=DeviceRuntimeResponse)
async def get_device_runtime(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """
    获取设备运行时间统计

    返回:
    - supported: 是否支持运行时间统计
    - today_runtime: 当天运行时间（小时）
    - month_runtime: 当月运行时间（小时）
    """
    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    # 使用运行时间服务（按设备所属租户过滤时序数据）
    service = RuntimeService(db)

    # 检查是否支持
    supported = await service.supports_runtime(device.device_id)

    if not supported:
        return {
            "supported": False,
            "message": "当前协议版本不支持空调状态监控",
            "today_runtime": None,
            "month_runtime": None
        }

    # 计算运行时间（传入 last_seen_at 处理边界条件）
    today_runtime = await service.get_today_runtime(
        device.device_id, last_seen_at=device.last_seen_at
    )
    month_runtime = await service.get_month_runtime(
        device.device_id, last_seen_at=device.last_seen_at
    )

    return {
        "supported": True,
        "message": "",
        "today_runtime": today_runtime,
        "month_runtime": month_runtime
    }


# ============ 参数设置 API ============

@router.get("/{device_id}/params", response_model=DeviceParamsResponse)
async def get_device_params(
    device_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_READ))
):
    """
    获取设备支持的参数列表

    返回设备协议版本支持的所有可设置参数信息
    """
    from app.services.param_validator import ParamValidator
    from app.schemas.schemas import ParamInfoResponse

    visibility_conditions = await DevicePermissionService(db).conditions(current_user)
    result = await db.execute(
        select(Device).where(
            Device.id == device_id,
            *visibility_conditions
        )
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    validator = ParamValidator(device.protocol_version or "V10")
    param_mapping = validator.parser.get_param_mapping()

    params_list = []
    for code, info in param_mapping.items():
        params_list.append(ParamInfoResponse(
            code=code,
            name=info.get("name", ""),
            type=info.get("type", ""),
            range=info.get("range"),
            desc=info.get("desc"),
            current_value=None  # 当前值需要从设备设置中获取
        ))

    return DeviceParamsResponse(
        version=device.protocol_version or "V10",
        params=params_list,
        supported_codes=list(param_mapping.keys())
    )


@router.post("/batch/set-param", response_model=BatchOperationResponse)
async def batch_set_param(
    request: Request,
    batch_req: BatchSetParamRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_CONTROL))
):
    """
    批量设置设备参数

    同时设置多个设备的相同参数值

    权限要求：DEVICE_CONTROL（管理员和操作员）
    """
    from app.services.param_validator import ParamValidator
    from app.services.device_permission import DevicePermissionService

    log_service = OperationLogService()
    permission_service = DevicePermissionService(db)
    success_count = 0
    failed_details = []

    # 验证所有参数
    for device_id in batch_req.device_ids:
        has_access = await permission_service.can_access_device(current_user, device_id)
        if not has_access:
            failed_details.append({
                "device_id": device_id,
                "reason": "无权访问此设备"
            })
            continue

        if not await permission_service.can_write_device(current_user, device_id):
            failed_details.append({
                "device_id": device_id,
                "reason": "无权操作其他租户的设备"
            })
            continue

        result = await db.execute(
            select(Device).where(Device.id == device_id)
        )
        device = result.scalar_one_or_none()

        if not device:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备不存在"
            })
            continue

        if not device.is_online:
            failed_details.append({
                "device_id": device_id,
                "reason": "设备离线，无法设置参数"
            })
            continue

        # 验证参数
        validator = ParamValidator(device.protocol_version or "V10")
        validation_results = validator.validate_batch(batch_req.params)

        invalid_params = [code for code, result in validation_results.items() if not result.valid]
        if invalid_params:
            failed_details.append({
                "device_id": device_id,
                "reason": f"参数验证失败: {', '.join(invalid_params)}"
            })
            continue

        # 发送参数设置消息
        mqtt = get_mqtt_client()
        timestamp = str(int(datetime.now(UTC).timestamp()))

        device_success = True
        for param_code, param_value in batch_req.params.items():
            topic = f"/down/{device.device_id}/set"
            payload = json.dumps({
                "Name": param_code,
                "Value": param_value,
                "timestamp": timestamp
            })

            if not mqtt.publish(topic, payload):
                device_success = False
                break

        if device_success:
            success_count += 1
        else:
            failed_details.append({
                "device_id": device_id,
                "reason": "MQTT 发送失败"
            })

    # 记录操作日志
    await log_service.log(
        db,
        user=current_user,
        action=ActionType.DEVICE_BATCH_CONTROL,
        resource_type=ResourceType.DEVICE,
        details={
            "device_ids": batch_req.device_ids,
            "operation": "batch_set_param",
            "params": batch_req.params,
            "success_count": success_count,
            "failed_count": len(failed_details)
        },
        ip_address=request.client.host if request.client else None
    )
    await db.commit()

    return BatchOperationResponse(
        success_count=success_count,
        failed_count=len(failed_details),
        failed_details=failed_details
    )


@router.post("/{device_id}/set-param", response_model=SetParamResponse)
async def set_device_param(
    device_id: int,
    param_req: SetParamRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.DEVICE_CONTROL))
):
    """
    设置单个设备参数

    发送 MQTT /set 消息到设备，设置指定参数值

    权限要求：DEVICE_CONTROL（管理员和操作员）
    """
    from app.services.param_validator import ParamValidator
    from app.services.device_permission import DevicePermissionService

    # 检查设备访问权限
    permission_service = DevicePermissionService(db)
    has_access = await permission_service.can_access_device(current_user, device_id)
    if not has_access:
        raise HTTPException(status_code=403, detail="无权访问此设备")
    # 跨租户授权的设备只读
    if not await permission_service.can_write_device(current_user, device_id):
        raise HTTPException(status_code=403, detail="无权操作其他租户的设备")

    result = await db.execute(
        select(Device).where(Device.id == device_id)
    )
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(status_code=404, detail="设备不存在")

    # 参数验证
    validator = ParamValidator(device.protocol_version or "V10")
    validation_result = validator.validate(param_req.param_code, param_req.param_value)

    if not validation_result.valid:
        return SetParamResponse(
            success=False,
            message=f"参数验证失败: {validation_result.error}",
            param_code=param_req.param_code,
            validation_errors=[validation_result.error]
        )

    # 检查设备是否在线
    if not device.is_online:
        return SetParamResponse(
            success=False,
            message="设备离线，无法设置参数",
            param_code=param_req.param_code,
            validation_errors=["设备离线"]
        )

    # 发送 MQTT 消息
    mqtt = get_mqtt_client()
    topic = f"/down/{device.device_id}/set"
    payload = json.dumps({
        "Name": param_req.param_code,
        "Value": param_req.param_value,
        "timestamp": str(int(datetime.now(UTC).timestamp()))
    })

    if mqtt.publish(topic, payload):
        # 记录操作日志
        log_service = OperationLogService()
        await log_service.log(
            db,
            user=current_user,
            action=ActionType.DEVICE_CONTROL,
            resource_type=ResourceType.DEVICE,
            details={
                "device_id": device_id,
                "device_name": device.name,
                "operation": "set_param",
                "param_code": param_req.param_code,
                "param_value": param_req.param_value
            },
            ip_address=request.client.host if request.client else None
        )
        await db.commit()

        return SetParamResponse(
            success=True,
            message="参数设置命令已发送",
            param_code=param_req.param_code
        )
    else:
        return SetParamResponse(
            success=False,
            message="MQTT 发送失败",
            param_code=param_req.param_code,
            validation_errors=["MQTT 连接异常"]
        )


