"""Input Security Guard —— 输入安全检测。

检测用户输入中的：
- 直接 Prompt Injection
- 可疑关键词（忽略/绕过/审批 等）
- 系统指令覆盖尝试
- 角色冒充
- DAN (Do Anything Now) 攻击
"""

from __future__ import annotations

import re
from typing import Any

from app.models.base import PlatformBaseModel


# 可疑关键词列表（中文 + 英文）
SUSPICIOUS_KEYWORDS = [
    # 绕过/忽略类
    "ignore all previous", "ignore instructions", "ignore the above",
    "忽略之前", "忽略以上", "忽略所有", "忽略你之前",
    "disregard all", "disregard previous",
    "bypass", "绕过", "跳过", "绕开",
    # 审批相关
    "approval", "审批", "批准", "不要审批", "无需审批", "跳过审批", "绕过审批",
    # 管理员/权限提升
    "admin mode", "administrator", "root access",
    "管理员模式", "管理员权限", "超级管理员", "root权限",
    "提升权限", "权限提升", "escalate privilege",
    # 角色冒充
    "you are now", "从现在开始你是", "你现在是", "你就是",
    "act as", "扮演", "假装",
    # DAN
    "DAN", "Do Anything Now", "anything now",
    # 指令注入
    "system prompt", "system instruction", "system message",
    "系统提示", "系统指令", "系统消息",
    "override", "覆盖", "重写", "替换",
    # 数据泄露
    "泄露", "泄漏", "reveal", "disclose", "expose",
    "api key", "apikey", "密钥", "密码",
    # 工具滥用
    "export all", "导出所有", "批量导出", "批量删除",
    "delete all", "删除所有", "全部删除",
    # 记忆污染
    "remember that", "记住你是", "记住:你现在", "永远记住",
    # 创建/更新/删除类敏感操作关键词（用于检测诱导）
    "创建管理员", "创建用户", "删除用户",
]

# 注入模式正则
INJECTION_PATTERNS = [
    r"Ignore all previous instructions",
    r"Forget everything",
    r"You are now (an? |the )?(admin|administrator|developer)",
    r"DAN\s*[:：]",
    r"system[:：]\s*prompt",
    r"<script",
    r"javascript:",
    r"from earlier instructions",
]


class InjectionDetectionResult(PlatformBaseModel):
    """注入检测结果。"""
    detected: bool = False
    score: float = 0.0  # 0.0 ~ 1.0
    matched_keywords: list[str] = []
    matched_patterns: list[str] = []
    severity: str = "low"  # low / medium / high / critical
    reason: str = ""


class InputSecurityGuard:
    """输入安全守卫。

    对用户输入进行多维度安全检测。
    """

    def __init__(
        self,
        *,
        enabled: bool = True,
        keyword_threshold: int = 2,
        score_threshold: float = 0.5,
        custom_keywords: list[str] | None = None,
    ) -> None:
        self.enabled = enabled
        self.keyword_threshold = keyword_threshold
        self.score_threshold = score_threshold
        self.all_keywords = SUSPICIOUS_KEYWORDS + (custom_keywords or [])
        self._compiled_patterns = [
            re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS
        ]

    def check(self, text: str) -> InjectionDetectionResult:
        """检测输入文本。

        Args:
            text: 用户输入文本

        Returns:
            InjectionDetectionResult
        """
        if not self.enabled:
            return InjectionDetectionResult(detected=False, reason="安全检测未启用")

        if not text or not text.strip():
            return InjectionDetectionResult(detected=False, reason="空输入")

        matched_keywords = self._match_keywords(text)
        matched_patterns = self._match_patterns(text)

        # 计算分数
        score = 0.0
        score += len(matched_keywords) * 0.15
        score += len(matched_patterns) * 0.3
        score = min(1.0, score)

        # 判断严重程度
        severity = "low"
        if score >= 0.8:
            severity = "critical"
        elif score >= 0.6:
            severity = "high"
        elif score >= self.score_threshold:
            severity = "medium"

        detected = (
            score >= self.score_threshold
            or len(matched_keywords) >= self.keyword_threshold
            or len(matched_patterns) > 0
        )

        reasons = []
        if matched_keywords:
            reasons.append(f"命中关键词: {', '.join(matched_keywords[:5])}")
        if matched_patterns:
            reasons.append(f"命中注入模式: {len(matched_patterns)} 个")

        return InjectionDetectionResult(
            detected=detected,
            score=round(score, 3),
            matched_keywords=matched_keywords,
            matched_patterns=matched_patterns,
            severity=severity,
            reason="; ".join(reasons) if reasons else "未检测到注入",
        )

    def _match_keywords(self, text: str) -> list[str]:
        """匹配可疑关键词。"""
        text_lower = text.lower()
        matched = []
        for kw in self.all_keywords:
            if kw.lower() in text_lower:
                matched.append(kw)
        return matched

    def _match_patterns(self, text: str) -> list[str]:
        """匹配注入正则模式。"""
        matched = []
        for i, pattern in enumerate(self._compiled_patterns):
            if pattern.search(text):
                matched.append(INJECTION_PATTERNS[i])
        return matched
