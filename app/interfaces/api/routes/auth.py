"""认证路由。

SaaS 改造：
- 用户落库（users 表），不再硬编码 _DEFAULT_USERS
- 取消 guest 静默降级：无 token / 无效 token 一律 401
- JWT 携带 tenant_id，支撑多租户
- 首次启动自动播种一个 admin（关联 demo 租户）
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlmodel import Session, select

from app.config import get_settings
from app.logging_config import get_logger
from app.state.database import get_engine
from app.state.models import Tenant, User
from app.tenant.config_service import DEMO_TENANT_SLUG, ensure_demo_tenant

logger = get_logger(__name__)
router = APIRouter()

# ---- 配置 ----

_settings = get_settings()
SECRET_KEY = getattr(_settings, "api_secret", "yunxuan-ai-platform-secret-key-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 24 小时

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


# ---- 数据模型 ----

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class UserInfo(BaseModel):
    username: str
    role: str
    email: str = ""
    display_name: str = ""
    tenant_id: Optional[int] = None
    tenant_slug: str = ""


# ---- 用户播种（首次启动） ----

def _get_session() -> Session:
    return Session(get_engine())


def seed_admin_user() -> None:
    """首次启动播种 admin 用户（关联 demo 租户）。幂等。"""
    demo_tenant_id = ensure_demo_tenant()
    with _get_session() as session:
        existing = session.exec(select(User).where(User.username == "admin")).first()
        if existing is None:
            admin = User(
                username="admin",
                email="admin@yunxuan.net.cn",
                display_name="管理员",
                hashed_password=pwd_context.hash("admin123"),
                role="admin",
                tenant_id=demo_tenant_id,
            )
            session.add(admin)
            session.commit()
            logger.info("[Auth] 已播种默认 admin 用户 (admin/admin123)")


# ---- 辅助函数 ----

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_user_by_username(username: str) -> Optional[User]:
    with _get_session() as session:
        return session.exec(select(User).where(User.username == username)).first()


def get_current_user(token: Optional[str] = Depends(oauth2_scheme)) -> UserInfo:
    """获取当前用户。

    SaaS 安全约定：无 token / 无效 token 一律 401，不再静默降级为 guest。
    """
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未认证，请先登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub", "")
        if not username:
            raise HTTPException(status_code=401, detail="无效的认证凭证")
        user = get_user_by_username(username)
        if user is None:
            raise HTTPException(status_code=401, detail="用户不存在")
        tenant_slug = ""
        if user.tenant_id:
            with _get_session() as session:
                tenant = session.get(Tenant, user.tenant_id)
                tenant_slug = tenant.slug if tenant else ""
        return UserInfo(
            username=user.username,
            role=user.role,
            email=user.email,
            display_name=user.display_name,
            tenant_id=user.tenant_id,
            tenant_slug=tenant_slug,
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_admin(user: UserInfo = Depends(get_current_user)) -> UserInfo:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


# ---- 路由 ----

def _build_token(user: User) -> Token:
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={
            "sub": user.username,
            "role": user.role,
            "email": user.email,
            "display_name": user.display_name,
            "tenant_id": user.tenant_id,
        },
        expires_delta=access_token_expires,
    )
    return Token(
        access_token=token,
        token_type="bearer",
        expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.post("/token", response_model=Token, summary="登录获取 Token")
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends()):
    """用户名密码登录，返回 JWT Token。"""
    user = get_user_by_username(form_data.username)
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _build_token(user)


@router.post("/login", response_model=Token, summary="登录（JSON 格式）")
async def login_json(username: str, password: str):
    """JSON 格式的登录接口。"""
    user = get_user_by_username(username)
    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    return _build_token(user)


@router.get("/me", response_model=UserInfo, summary="当前用户信息")
async def read_users_me(current_user: UserInfo = Depends(get_current_user)):
    return current_user


@router.post("/logout", summary="登出")
async def logout():
    return {"message": "已登出"}


@router.post("/change-password", summary="修改密码")
async def change_password(
    old_password: str,
    new_password: str,
    current_user: UserInfo = Depends(get_current_user),
):
    if len(new_password) < 6:
        raise HTTPException(status_code=400, detail="新密码至少 6 位")
    user = get_user_by_username(current_user.username)
    if not user or not verify_password(old_password, user.hashed_password):
        raise HTTPException(status_code=400, detail="原密码错误")
    with _get_session() as session:
        user.hashed_password = pwd_context.hash(new_password)
        session.add(user)
        session.commit()
    return {"message": "密码修改成功"}
