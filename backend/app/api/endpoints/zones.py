"""分区 API 端点
包含分区管理和分区授权管理

可见性规则：
- 系统管理员：全部分区，可管理所有分区
- 其他用户：可见本租户分区 + 被授权给本租户的分区；只能管理本租户的分区
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Tenant, User, Zone
from app.models.models import ZoneTenant
from app.schemas import Message, ZoneCreate, ZoneResponse, ZoneUpdate
from app.services.device_permission import DevicePermissionService
from app.services.permissions import Permission, require_permission

router = APIRouter()


async def _get_manageable_zone(db: AsyncSession, zone_id: int, user: User) -> Zone | None:
    """获取用户可管理的分区：本租户的分区；系统管理员可管理所有分区"""
    query = select(Zone).where(Zone.id == zone_id)
    if not user.is_system_admin:
        query = query.where(Zone.tenant_id == user.tenant_id)
    result = await db.execute(query)
    return result.scalar_one_or_none()


# ============ 分区基础管理 ============

@router.get("", response_model=list[ZoneResponse])
async def list_zones(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_READ))
):
    """获取分区列表（本租户分区 + 被授权给本租户的分区；系统管理员看到全部）"""
    if current_user.is_system_admin:
        query = select(Zone).order_by(Zone.sort_order)
    else:
        authorized_zone_ids = await DevicePermissionService(db).authorized_zone_ids(current_user)
        query = (
            select(Zone)
            .where(
                or_(
                    Zone.tenant_id == current_user.tenant_id,
                    Zone.id.in_(authorized_zone_ids)
                )
            )
            .order_by(Zone.sort_order)
        )
    result = await db.execute(query)
    return result.scalars().all()


@router.post("", response_model=ZoneResponse, status_code=status.HTTP_201_CREATED)
async def create_zone(
    zone_in: ZoneCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_CREATE))
):
    """创建分区，自动授权给分区所属租户

    普通用户只能为本租户创建分区；系统管理员可以通过 tenant_id 指定租户。
    """
    if current_user.is_system_admin:
        tenant_id = zone_in.tenant_id if zone_in.tenant_id is not None else current_user.tenant_id
        tenant_result = await db.execute(select(Tenant).where(Tenant.id == tenant_id))
        if not tenant_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="租户不存在")
    else:
        if zone_in.tenant_id is not None and zone_in.tenant_id != current_user.tenant_id:
            raise HTTPException(status_code=403, detail="无权为其他租户创建分区")
        tenant_id = current_user.tenant_id

    # 上级分区必须属于同一租户
    if zone_in.parent_id is not None:
        parent_result = await db.execute(select(Zone).where(Zone.id == zone_in.parent_id))
        parent_zone = parent_result.scalar_one_or_none()
        if not parent_zone or parent_zone.tenant_id != tenant_id:
            raise HTTPException(status_code=400, detail="上级分区不存在或不属于该租户")

    zone = Zone(
        tenant_id=tenant_id,
        name=zone_in.name,
        parent_id=zone_in.parent_id,
        description=zone_in.description,
        sort_order=zone_in.sort_order
    )
    db.add(zone)
    await db.commit()
    await db.refresh(zone)

    # 自动授权给分区所属租户
    zone_tenant = ZoneTenant(
        zone_id=zone.id,
        tenant_id=tenant_id
    )
    db.add(zone_tenant)
    await db.commit()

    return zone


@router.put("/{zone_id}", response_model=ZoneResponse)
async def update_zone(
    zone_id: int,
    zone_in: ZoneUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_UPDATE))
):
    """更新分区"""
    zone = await _get_manageable_zone(db, zone_id, current_user)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    update_data = zone_in.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(zone, field, value)

    await db.commit()
    await db.refresh(zone)
    return zone


@router.delete("/{zone_id}", response_model=Message)
async def delete_zone(
    zone_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_DELETE))
):
    """删除分区"""
    zone = await _get_manageable_zone(db, zone_id, current_user)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    await db.delete(zone)
    await db.commit()
    return Message(message="分区已删除")


# ============ 分区授权管理（仅管理员） ============

@router.get("/{zone_id}/authorizations", response_model=list[dict])
async def list_zone_authorizations(
    zone_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_READ))
):
    """获取分区的授权列表"""
    zone = await _get_manageable_zone(db, zone_id, current_user)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    # 查询授权列表
    result = await db.execute(
        select(ZoneTenant).where(ZoneTenant.zone_id == zone_id)
    )
    authorizations = result.scalars().all()

    return [
        {
            "id": auth.id,
            "zone_id": auth.zone_id,
            "tenant_id": auth.tenant_id,
            "created_at": auth.created_at
        }
        for auth in authorizations
    ]


@router.post("/{zone_id}/authorizations", response_model=dict, status_code=status.HTTP_201_CREATED)
async def authorize_zone_to_tenant(
    zone_id: int,
    tenant_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_UPDATE))
):
    """将分区授权给指定租户"""
    zone = await _get_manageable_zone(db, zone_id, current_user)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    # 检查目标租户是否存在
    result = await db.execute(
        select(Tenant).where(Tenant.id == tenant_id)
    )
    target_tenant = result.scalar_one_or_none()
    if not target_tenant:
        raise HTTPException(status_code=404, detail="目标租户不存在")

    # 检查是否已授权
    result = await db.execute(
        select(ZoneTenant).where(
            and_(
                ZoneTenant.zone_id == zone_id,
                ZoneTenant.tenant_id == tenant_id
            )
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="分区已授权给该租户")

    # 创建授权关系
    zone_tenant = ZoneTenant(
        zone_id=zone_id,
        tenant_id=tenant_id
    )
    db.add(zone_tenant)
    await db.commit()
    await db.refresh(zone_tenant)

    return {
        "id": zone_tenant.id,
        "zone_id": zone_tenant.zone_id,
        "tenant_id": zone_tenant.tenant_id,
        "created_at": zone_tenant.created_at
    }


@router.delete("/{zone_id}/authorizations/{tenant_id}", response_model=Message)
async def remove_zone_authorization(
    zone_id: int,
    tenant_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ZONE_UPDATE))
):
    """移除分区对指定租户的授权"""
    zone = await _get_manageable_zone(db, zone_id, current_user)
    if not zone:
        raise HTTPException(status_code=404, detail="分区不存在")

    # 查找授权关系
    result = await db.execute(
        select(ZoneTenant).where(
            and_(
                ZoneTenant.zone_id == zone_id,
                ZoneTenant.tenant_id == tenant_id
            )
        )
    )
    zone_tenant = result.scalar_one_or_none()
    if not zone_tenant:
        raise HTTPException(status_code=404, detail="授权关系不存在")

    # 删除授权关系
    await db.delete(zone_tenant)
    await db.commit()

    return Message(message="授权已移除")
