"""租户与用户管理路由（SaaS 管理面）。

仅 admin 可调用：
- 列出 / 创建租户
- 列出租户成员、创建新用户（含 admin）
- 查看 / 设置租户级配置（敏感项加密存储）
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.interfaces.api.routes.auth import (
    UserInfo,
    _get_session,
    pwd_context,
    require_admin,
)
from app.logging_config import get_logger
from app.state.models import Tenant, TenantConfig, TenantMember, User
from app.tenant.config_service import get_config, list_configs, set_config

logger = get_logger(__name__)
router = APIRouter()


# ---- Schemas ----

class TenantCreate(BaseModel):
    name: str
    slug: str
    plan: str = "free"
    monthly_token_quota: int = 0
    monthly_workflow_quota: int = 0


class UserCreate(BaseModel):
    username: str
    password: str
    display_name: str = ""
    email: str = ""
    role: str = "developer"  # admin / developer / viewer
    tenant_id: int


class ConfigSet(BaseModel):
    key: str
    value: str
    is_secret: bool = False


# ---- 租户 ----

@router.get("", summary="列出全部租户（admin）")
async def list_tenants(_: UserInfo = Depends(require_admin)):
    with _get_session() as session:
        tenants = session.exec(select(Tenant)).all()
        return [{
            "id": t.id,
            "name": t.name,
            "slug": t.slug,
            "plan": t.plan,
            "monthly_token_quota": t.monthly_token_quota,
            "monthly_workflow_quota": t.monthly_workflow_quota,
            "created_at": t.created_at.isoformat() if t.created_at else "",
        } for t in tenants]


@router.post("", summary="创建租户（admin）")
async def create_tenant(body: TenantCreate, _: UserInfo = Depends(require_admin)):
    with _get_session() as session:
        existing = session.exec(select(Tenant).where(Tenant.slug == body.slug)).first()
        if existing:
            raise HTTPException(status_code=409, detail=f"租户 slug 已存在: {body.slug}")
        t = Tenant(
            name=body.name,
            slug=body.slug,
            plan=body.plan,
            monthly_token_quota=body.monthly_token_quota,
            monthly_workflow_quota=body.monthly_workflow_quota,
        )
        session.add(t)
        session.commit()
        session.refresh(t)
        logger.info(f"[Tenant] 创建租户: {t.slug} (id={t.id})")
        return {"id": t.id, "slug": t.slug, "name": t.name}


# ---- 租户成员 / 用户 ----

@router.get("/{tenant_id}/users", summary="列出租户内用户（admin）")
async def list_users(tenant_id: int, _: UserInfo = Depends(require_admin)):
    with _get_session() as session:
        users = session.exec(select(User).where(User.tenant_id == tenant_id)).all()
        return [{
            "id": u.id,
            "username": u.username,
            "display_name": u.display_name,
            "email": u.email,
            "role": u.role,
            "tenant_id": u.tenant_id,
        } for u in users]


@router.post("/{tenant_id}/users", summary="在租户下创建用户/admin（admin）")
async def create_user(tenant_id: int, body: UserCreate, _: UserInfo = Depends(require_admin)):
    # 路径与 body 的 tenant_id 保持一致
    tid = body.tenant_id or tenant_id
    with _get_session() as session:
        tenant = session.get(Tenant, tid)
        if not tenant:
            raise HTTPException(status_code=404, detail=f"租户不存在: {tid}")
        existing = session.exec(select(User).where(User.username == body.username)).first()
        if existing:
            raise HTTPException(status_code=409, detail=f"用户已存在: {body.username}")
        if len(body.password) < 6:
            raise HTTPException(status_code=400, detail="密码至少 6 位")
        u = User(
            username=body.username,
            email=body.email,
            display_name=body.display_name or body.username,
            hashed_password=pwd_context.hash(body.password),
            role=body.role,
            tenant_id=tid,
        )
        session.add(u)
        # 同时写一条成员关系
        session.add(TenantMember(tenant_id=tid, user_id=None, role=body.role))
        session.commit()
        session.refresh(u)
        # 回填 member.user_id
        member = session.exec(
            select(TenantMember).where(TenantMember.tenant_id == tid, TenantMember.user_id.is_(None))
        ).first()
        if member:
            member.user_id = u.id
            session.add(member)
            session.commit()
        logger.info(f"[Tenant] 创建用户 {body.username} (tenant={tid}, role={body.role})")
        return {"id": u.id, "username": u.username, "role": u.role, "tenant_id": tid}


# ---- 租户配置 ----

@router.get("/{tenant_id}/config", summary="列出租户配置（admin）")
async def get_tenant_configs(tenant_id: int, _: UserInfo = Depends(require_admin)):
    return list_configs(tenant_id)


@router.put("/{tenant_id}/config", summary="设置租户配置（admin，敏感项加密）")
async def set_tenant_config(tenant_id: int, body: ConfigSet, _: UserInfo = Depends(require_admin)):
    set_config(tenant_id, body.key, body.value, is_secret=body.is_secret)
    return {"ok": True, "key": body.key, "is_secret": body.is_secret}
