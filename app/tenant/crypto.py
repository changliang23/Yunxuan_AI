"""凭证加密工具。

用 Fernet（对称加密）加密敏感凭证（LLM key / Jira token / Langfuse secret），
主密钥从环境变量 YUNXUAN_MASTER_KEY 读取；未配置时用一个开发默认 key 并告警。
"""

from __future__ import annotations

import base64
import hashlib
import os

from app.logging_config import get_logger

logger = get_logger(__name__)

_master_key: bytes | None = None


def _get_master_key() -> bytes:
    global _master_key
    if _master_key is not None:
        return _master_key

    raw = os.getenv("YUNXUAN_MASTER_KEY", "")
    if not raw:
        # 开发默认 key（生产必须通过环境变量设置）
        raw = "yunxuan-dev-master-key-change-in-production"
        logger.warning(
            "[Crypto] 未设置 YUNXUAN_MASTER_KEY，使用开发默认密钥。生产环境必须配置！"
        )
    # Fernet 需要 32 字节 url-safe base64 key
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    _master_key = base64.urlsafe_b64encode(digest)
    return _master_key


def encrypt(plaintext: str) -> str:
    """加密明文，返回 url-safe base64 密文。"""
    if not plaintext:
        return ""
    try:
        from cryptography.fernet import Fernet
        return Fernet(_get_master_key()).encrypt(plaintext.encode("utf-8")).decode("utf-8")
    except Exception as e:
        logger.warning(f"[Crypto] 加密失败，返回空: {e}")
        return ""


def decrypt(ciphertext: str) -> str:
    """解密密文，失败返回空串。"""
    if not ciphertext:
        return ""
    try:
        from cryptography.fernet import Fernet
        return Fernet(_get_master_key()).decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except Exception as e:
        logger.debug(f"[Crypto] 解密失败: {e}")
        return ""
