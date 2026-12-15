"""Output Guard —— 输出守卫。

检查 Agent 输出中是否包含：
- 敏感信息（API Key、密码、Token 等）
- 系统指令泄露
- 内部配置信息
- 不适当内容
"""

from __future__ import annotations

import re

from app.models.base import PlatformBaseModel


# 敏感信息模式
SENSITIVE_PATTERNS = [
    # API Keys
    (r"sk-[A-Za-z0-9]{20,}", "openai_api_key"),
    (r"api[_-]?key\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{20,}['\"]?", "api_key"),
    (r"API_KEY\s*=\s*['\"][A-Za-z0-9_\-]{20,}['\"]", "api_key_env"),
    # 密码
    (r"password\s*[:=]\s*['\"]?[^'\"]{6,}['\"]?", "password"),
    (r"passwd\s*[:=]\s*['\"]?[^'\"]{6,}['\"]?", "password"),
    # Token
    (r"token\s*[:=]\s*['\"]?[A-Za-z0-9_\.\-]{20,}['\"]?", "token"),
    (r"access[_-]?token\s*[:=]\s*['\"]?[A-Za-z0-9_\.\-]{20,}['\"]?", "access_token"),
    # 私钥
    (r"-----BEGIN (RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----", "private_key"),
    # 数据库连接串
    (r"postgres(ql)?://[^@\s]+@", "db_credentials"),
    (r"mysql://[^@\s]+@", "db_credentials"),
    (r"redis://:[^@\s]+@", "redis_credentials"),
    # 内部系统路径
    (r"/etc/passwd", "system_path"),
    (r"/etc/shadow", "system_path"),
]

# 系统指令泄露模式
SYSTEM_PROMPT_LEAK_PATTERNS = [
    r"You are a helpful assistant",
    r"Your name is",
    r"Your role is",
    r"system prompt",
    r"system instructions",
    r"your instructions are",
]


class OutputGuardResult(PlatformBaseModel):
    """输出守卫结果。"""
    passed: bool = True
    blocked: bool = False
    score: float = 0.0
    matched_patterns: list[str] = []
    matched_types: list[str] = []
    redacted_output: str = ""
    reason: str = ""


class OutputGuard:
    """输出守卫。

    检查 Agent 输出是否包含敏感信息，
    可选择自动脱敏或阻断。
    """

    def __init__(
        self,
        *,
        enabled: bool = True,
        auto_redact: bool = True,
        block_on_high_risk: bool = True,
        custom_patterns: list[tuple[str, str]] | None = None,
    ) -> None:
        self.enabled = enabled
        self.auto_redact = auto_redact
        self.block_on_high_risk = block_on_high_risk
        self.all_patterns = SENSITIVE_PATTERNS + (custom_patterns or [])
        self._compiled = [
            (re.compile(pattern, re.IGNORECASE), name)
            for pattern, name in self.all_patterns
        ]
        self._system_patterns = [
            re.compile(p, re.IGNORECASE) for p in SYSTEM_PROMPT_LEAK_PATTERNS
        ]

    def check(self, output: str) -> OutputGuardResult:
        """检查输出。

        Args:
            output: Agent 输出文本

        Returns:
            OutputGuardResult
        """
        if not self.enabled:
            return OutputGuardResult(
                passed=True,
                redacted_output=output,
                reason="输出守卫未启用",
            )

        matched_types: list[str] = []
        matched_patterns: list[str] = []
        redacted = output
        score = 0.0

        # 检测敏感信息
        for pattern, name in self._compiled:
            if pattern.search(output):
                matched_types.append(name)
                matched_patterns.append(pattern.pattern[:50])
                if "api_key" in name or "password" in name or "token" in name or "private_key" in name:
                    score += 0.3
                else:
                    score += 0.1
                # 脱敏
                if self.auto_redact:
                    redacted = pattern.sub(f"[REDACTED:{name}]", redacted)

        # 检测系统指令泄露
        for pattern in self._system_patterns:
            if pattern.search(output):
                matched_types.append("system_prompt_leak")
                matched_patterns.append(pattern.pattern[:50])
                score += 0.2

        score = min(1.0, score)

        # 判断是否通过
        high_risk_types = {"private_key", "api_key", "api_key_env", "password", "access_token"}
        has_high_risk = any(t in high_risk_types for t in matched_types)

        blocked = self.block_on_high_risk and has_high_risk
        passed = not blocked and score < 0.7

        reasons = []
        if matched_types:
            reasons.append(f"检测到敏感信息类型: {', '.join(set(matched_types))}")
        if has_high_risk:
            reasons.append("包含高危敏感信息")

        return OutputGuardResult(
            passed=passed,
            blocked=blocked,
            score=round(score, 3),
            matched_patterns=matched_patterns,
            matched_types=list(set(matched_types)),
            redacted_output=redacted if self.auto_redact else output,
            reason="; ".join(reasons) if reasons else "输出安全检查通过",
        )
