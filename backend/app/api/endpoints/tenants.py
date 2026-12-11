"""租户 API 端点

- 系统管理员（is_system_admin）：可查看全部租户、新增租户
- 租户管理员：只能查看本租户
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Tenant, User
from app.schemas import TenantCreate
from app.services.auth import get_current_user
from app.services.permissions import Permission, require_permission

router = APIRouter()


@router.get("", response_model=list[dict])
async def list_tenants(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.USER_CREATE))
):
    """获取租户列表

    系统管理员看到全部租户；租户管理员只看到本租户。
    """
    query = select(Tenant)
    if not current_user.is_system_admin:
        query = query.where(Tenant.id == current_user.tenant_id)
    result = await db.execute(query.order_by(Tenant.id))
    tenants = result.scalars().all()
    return [
        {
            "id": t.id,
            "name": t.name,
            "code": t.code,
            "created_at": t.created_at
        }
        for t in tenants
    ]


@router.post("", response_model=dict, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    tenant_in: TenantCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """新增租户（仅系统管理员）"""
    if not current_user.is_system_admin:
        raise HTTPException(status_code=403, detail="仅系统管理员可以新增租户")

    # 检查租户编码是否已存在
    result = await db.execute(select(Tenant).where(Tenant.code == tenant_in.code))
    if result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="租户编码已存在")

    tenant = Tenant(
        name=tenant_in.name,
        code=tenant_in.code,
        settings=tenant_in.settings or {}
    )
    db.add(tenant)
    await db.commit()
    await db.refresh(tenant)

    return {
        "id": tenant.id,
        "name": tenant.name,
        "code": tenant.code,
        "created_at": tenant.created_at
    }


@router.get("/me", response_model=dict)
async def get_current_tenant(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取当前用户所属租户信息"""
    result = await db.execute(
        select(Tenant).where(Tenant.id == current_user.tenant_id)
    )
    tenant = result.scalar_one_or_none()
    if not tenant:
        return {"id": 0, "name": "未知", "code": "unknown"}

    return {
        "id": tenant.id,
        "name": tenant.name,
        "code": tenant.code,
        "created_at": tenant.created_at
    }
