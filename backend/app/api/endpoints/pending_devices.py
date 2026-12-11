"""
待注册设备 API（仅系统管理员）

未知 IMEI 上线时由 MQTT 处理器记录到待注册列表；系统管理员审核通过后才创建正式设备。
仪表盘和设备列表只统计已注册设备。
"""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Device, PendingDevice, User, Zone
from app.schemas import (
    BatchOperationResponse,
    DeviceResponse,
    Message,
    PendingDeviceApproveRequest,
    PendingDeviceBatchApproveRequest,
    PendingDeviceListResponse,
    PendingDeviceResponse,
)
from app.services.auth import get_current_user
from app.services.operation_log import ActionType, OperationLogService, ResourceType

router = APIRouter()


async def require_system_admin(current_user: User = Depends(get_current_user)) -> User:
    """仅系统管理员可管理待注册设备"""
    if not current_user.is_system_admin:
        raise HTTPException(status_code=403, detail="仅系统管理员可以管理待注册设备")
    return current_user


async def _get_pending_for_update(db: AsyncSession, pending_id: int) -> PendingDevice | None:
    """查询待注册记录并加行锁，防止同一条记录被并发批准"""
    result = await db.execute(
        select(PendingDevice).where(PendingDevice.id == pending_id).with_for_update()
    )
    return result.scalar_one_or_none()


async def _approve_one(
    db: AsyncSession,
    pending: PendingDevice,
    zone: Zone,
    name: str | None,
    user: User
) -> tuple[Device | None, str | None]:
    """批准一条待注册记录，返回 (设备, 错误原因)"""
    if pending.status != "pending":
        return None, "该记录已处理"

    existing = await db.execute(
        select(Device.id).where(Device.device_id == pending.device_id)
    )
    if existing.scalar_one_or_none() is not None:
        return None, "设备已注册"

    params = pending.params or {}
    device = Device(
        tenant_id=zone.tenant_id,
        zone_id=zone.id,
        device_id=pending.device_id,
        name=name or f"设备_{pending.device_id[-6:]}",
        protocol_version=pending.protocol_version or "V10",
        sim_card=params.get("Sim"),
        firmware_version=str(params["Ver"]) if params.get("Ver") is not None else None,
        settings=params,
    )
    db.add(device)
    await db.flush()

    pending.status = "approved"
    pending.reviewed_by = user.id
    pending.reviewed_at = datetime.now(UTC)
    pending.created_device_id = device.id

    await OperationLogService().log(
        db,
        user=user,
        action=ActionType.DEVICE_APPROVE_PENDING,
        resource_type=ResourceType.DEVICE,
        resource_id=device.device_id,
        details={
            "pending_id": pending.id,
            "zone_id": zone.id,
            "tenant_id": zone.tenant_id,
        }
    )
    return device, None


@router.get("", response_model=PendingDeviceListResponse)
async def list_pending_devices(
    status_filter: str = Query("pending", alias="status", description="pending（默认）/approved/rejected/all"),
    keyword: str | None = Query(None, description="按 IMEI 模糊查询"),
    skip: int = Query(0, ge=0, description="跳过条数"),
    limit: int = Query(20, ge=1, le=100, description="返回条数"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_system_admin)
):
    """获取待注册设备列表（默认只显示待审核）"""
    conditions = []
    if status_filter != "all":
        conditions.append(PendingDevice.status == status_filter)
    if keyword:
        conditions.append(PendingDevice.device_id.ilike(f"%{keyword}%"))

    total_result = await db.execute(
        select(func.count(PendingDevice.id)).where(*conditions)
    )
    total = total_result.scalar() or 0

    result = await db.execute(
        select(PendingDevice)
        .where(*conditions)
        .order_by(PendingDevice.last_seen_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return PendingDeviceListResponse(
        items=[PendingDeviceResponse.model_validate(p) for p in result.scalars().all()],
        total=total,
        skip=skip,
        limit=limit
    )


@router.get("/count")
async def count_pending_devices(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_system_admin)
):
    """获取待审核数量"""
    result = await db.execute(
        select(func.count(PendingDevice.id)).where(PendingDevice.status == "pending")
    )
    return {"pending": result.scalar() or 0}


@router.post("/batch-approve", response_model=BatchOperationResponse)
async def batch_approve_pending_devices(
    request: PendingDeviceBatchApproveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_system_admin)
):
    """批量批准待注册设备到指定分区"""
    zone = await db.get(Zone, request.zone_id)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    success_count = 0
    failed_details = []
    for pending_id in request.ids:
        pending = await _get_pending_for_update(db, pending_id)
        if not pending:
            failed_details.append({"id": pending_id, "reason": "记录不存在"})
            continue

        _, error = await _approve_one(db, pending, zone, None, current_user)
        if error:
            failed_details.append({"id": pending_id, "device_id": pending.device_id, "reason": error})
        else:
            success_count += 1

    try:
        await db.commit()
    except IntegrityError:
        # 设备 IMEI 唯一约束冲突（例如同时通过其他途径注册了同一 IMEI）
        await db.rollback()
        raise HTTPException(status_code=400, detail="设备已注册或数据冲突，请刷新后重试") from None
    return BatchOperationResponse(
        success_count=success_count,
        failed_count=len(failed_details),
        failed_details=failed_details
    )


@router.post("/{pending_id}/approve")
async def approve_pending_device(
    pending_id: int,
    request: PendingDeviceApproveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_system_admin)
):
    """批准待注册设备入网：创建设备并归入指定分区所属租户"""
    pending = await _get_pending_for_update(db, pending_id)
    if not pending:
        raise HTTPException(status_code=404, detail="待注册记录不存在")

    zone = await db.get(Zone, request.zone_id)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    device, error = await _approve_one(db, pending, zone, request.name, current_user)
    if error:
        raise HTTPException(status_code=400, detail=error)

    try:
        await db.commit()
    except IntegrityError:
        # 设备 IMEI 唯一约束冲突（例如同时通过其他途径注册了同一 IMEI）
        await db.rollback()
        raise HTTPException(status_code=400, detail="设备已注册") from None
    await db.refresh(device)
    await db.refresh(pending)

    return {
        "device": DeviceResponse.model_validate(device).model_dump(),
        "pending": PendingDeviceResponse.model_validate(pending).model_dump(),
    }


@router.post("/{pending_id}/reject", response_model=Message)
async def reject_pending_device(
    pending_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_system_admin)
):
    """忽略待注册设备（后续上报不再进入待注册列表）"""
    pending = await db.get(PendingDevice, pending_id)
    if not pending:
        raise HTTPException(status_code=404, detail="待注册记录不存在")
    if pending.status != "pending":
        raise HTTPException(status_code=400, detail="该记录已处理")

    pending.status = "rejected"
    pending.reviewed_by = current_user.id
    pending.reviewed_at = datetime.now(UTC)
    await db.commit()
    return Message(message="已忽略")


@router.delete("/{pending_id}", response_model=Message)
async def delete_pending_device(
    pending_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_system_admin)
):
    """删除待注册记录（设备再次上报时会重新进入待注册列表）"""
    pending = await db.get(PendingDevice, pending_id)
    if not pending:
        raise HTTPException(status_code=404, detail="待注册记录不存在")

    await db.delete(pending)
    await db.commit()
    return Message(message="记录已删除")
