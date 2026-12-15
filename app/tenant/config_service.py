"""租户配置运行时服务。

优先级：租户 DB 配置 > config.yaml 默认值（作为 demo 租户兜底）。

- 敏感凭证（is_secret=True）从 value_encrypted 解密读取
- 非敏感从 value_plain 读取
- 首次运行时，若 DB 无 demo 租户，把 config.yaml 的关键值初始化进去
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, select

from app.config import get_settings
from app.logging_config import get_logger
from app.state.database import get_engine
from app.state.models import Tenant, TenantConfig

from .crypto import decrypt, encrypt

logger = get_logger(__name__)

DEMO_TENANT_SLUG = "demo"


def _session() -> Session:
    return Session(get_engine())


def ensure_demo_tenant() -> int:
    """确保 demo 租户存在，并把 config.yaml 的值灌入 tenant_configs。

    返回 demo 租户 id。幂等。
    """
    with _session() as session:
        tenant = session.exec(select(Tenant).where(Tenant.slug == DEMO_TENANT_SLUG)).first()
        if tenant is None:
            tenant = Tenant(name="Demo 租户", slug=DEMO_TENANT_SLUG, plan="free")
            session.add(tenant)
            session.commit()
            session.refresh(tenant)
            logger.info(f"[Tenant] 创建 demo 租户 id={tenant.id}")

        # 把 config.yaml 的关键值同步为 demo 租户的配置（仅当 DB 无该 key 时）
        settings = get_settings()
        defaults: dict[str, tuple[str, bool]] = {
            # key: (value, is_secret)
            "llm.model": (settings.llm.model, False),
            "llm.base_url": (settings.llm.base_url, False),
            "llm.api_key": (settings.llm.api_key, True),
            "embedding.model": (settings.embedding.model, False),
            "embedding.api_key": (settings.embedding.api_key, True),
            "observability.tracing_backend": (settings.observability.tracing_backend, False),
            "observability.langfuse.public_key": (settings.observability.langfuse.public_key, False),
            "observability.langfuse.secret_key": (settings.observability.langfuse.secret_key, True),
            "observability.langfuse.host": (settings.observability.langfuse.host, False),
        }
        existing = session.exec(
            select(TenantConfig).where(TenantConfig.tenant_id == tenant.id)
        ).all()
        existing_keys = {c.key for c in existing}

        for key, (value, is_secret) in defaults.items():
            if not value or key in existing_keys:
                continue
            cfg = TenantConfig(
                tenant_id=tenant.id,
                key=key,
                value_encrypted=encrypt(value) if is_secret else "",
                value_plain="" if is_secret else value,
                is_secret=is_secret,
            )
            session.add(cfg)
        session.commit()
        return tenant.id


def get_tenant_id(slug: str = DEMO_TENANT_SLUG) -> int:
    with _session() as session:
        tenant = session.exec(select(Tenant).where(Tenant.slug == slug)).first()
        return tenant.id if tenant else ensure_demo_tenant()


def get_config(tenant_id: int, key: str) -> str:
    """读取租户配置；DB 无则回退到 config.yaml。"""
    with _session() as session:
        cfg = session.exec(
            select(TenantConfig).where(
                TenantConfig.tenant_id == tenant_id,
                TenantConfig.key == key,
            )
        ).first()
        if cfg is None:
            return ""
        return decrypt(cfg.value_encrypted) if cfg.is_secret else cfg.value_plain


def set_config(tenant_id: int, key: str, value: str, is_secret: bool = False) -> None:
    """写入/更新租户配置（运行时化，无需重启）。"""
    with _session() as session:
        cfg = session.exec(
            select(TenantConfig).where(
                TenantConfig.tenant_id == tenant_id,
                TenantConfig.key == key,
            )
        ).first()
        if cfg is None:
            cfg = TenantConfig(tenant_id=tenant_id, key=key)
        cfg.value_encrypted = encrypt(value) if is_secret else ""
        cfg.value_plain = "" if is_secret else value
        cfg.is_secret = is_secret
        session.add(cfg)
        session.commit()


def list_configs(tenant_id: int) -> list[dict[str, Any]]:
    """列出租户所有配置（secret 类型只显示是否已设置，不回显）。"""
    with _session() as session:
        cfgs = session.exec(select(TenantConfig).where(TenantConfig.tenant_id == tenant_id)).all()
        return [
            {
                "key": c.key,
                "is_secret": c.is_secret,
                "value": "***" if c.is_secret else c.value_plain,
            }
            for c in cfgs
        ]
