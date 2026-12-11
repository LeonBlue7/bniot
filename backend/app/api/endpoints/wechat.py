"""
微信小程序 API 端点
提供微信登录功能
"""
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import User
from app.schemas import (
    WechatBindRequest,
    WechatBindResponse,
    WechatLoginRequest,
    WechatLoginResponse,
    WechatUnbindResponse,
    UserResponse,
)
from app.services.auth import create_access_token, get_current_user
from app.services.wechat import get_wechat_openid_async

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/login", response_model=WechatLoginResponse)
async def wechat_login(
    request: WechatLoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    微信小程序登录

    流程:
    1. 使用 code 调用微信 API 获取 openid
    2. 根据 openid 查找已绑定微信的用户
    3. 如果用户存在且已启用，返回 token
    4. 如果用户不存在（未开通），返回 403：不自动创建用户

    未开通的用户需由管理员先在对应租户下创建账号，再由用户在"个人中心"绑定微信。
    （2026-12-11 起不再自动建档：自动创建的用户落在默认租户下，看不到任何设备。）

    Args:
        request: 包含微信 code 的请求

    Returns:
        WechatLoginResponse: 包含 token 和用户信息
    """
    # 获取 openid
    wechat_data = await get_wechat_openid_async(request.code)

    if not wechat_data or "openid" not in wechat_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="微信登录失败，无效的 code 或网络错误"
        )

    openid = wechat_data["openid"]

    # 查找已绑定该 openid 的用户
    result = await db.execute(
        select(User).where(User.wechat_openid == openid)
    )
    user = result.scalar_one_or_none()

    is_new_user = False

    if user:
        # 用户已存在，检查是否激活
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="用户已禁用"
            )

        # 更新最后登录时间
        user.last_login_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(user)

        logger.info(f"WeChat user login: {user.username}, openid: {openid[:8]}***")
    else:
        # 未开通的微信用户：不自动建档
        logger.warning(f"未开通的微信用户尝试登录: openid={openid[:8]}***")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="账号未开通，请联系管理员开通后绑定微信"
        )

    # 创建 JWT token
    access_token = create_access_token(
        data={"sub": user.username, "tenant_id": user.tenant_id}
    )

    return WechatLoginResponse(
        access_token=access_token,
        token_type="bearer",
        is_new_user=is_new_user,
        user=UserResponse.model_validate(user)
    )