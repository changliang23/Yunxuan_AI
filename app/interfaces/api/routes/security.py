"""安全层路由。

提供安全策略管理、安全事件查询、输入输出防护配置等 API。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)
router = APIRouter()


# ---- 数据模型 ----

class PolicyRule(BaseModel):
    id: str
    name: str
    description: str = ""
    permission: str  # READ / WRITE / HIGH_RISK / SYSTEM
    effect: str = "allow"  # allow / deny
    resources: list[str]
    conditions: dict = {}
    enabled: bool = True
    priority: int = 100


class PolicyRuleCreate(BaseModel):
    name: str
    description: str = ""
    permission: str
    effect: str = "allow"
    resources: list[str]
    conditions: dict = {}
    priority: int = 100


class SecurityEventQuery(BaseModel):
    event_type: str | None = None
    severity: str | None = None
    source: str | None = None
    limit: int = 50


class GuardrailConfig(BaseModel):
    """输入输出防护配置。"""
    prompt_injection_detection: bool = True
    data_leakage_protection: bool = True
    harmful_content_filter: bool = True
    pii_masking: bool = True
    output_length_limit: int = 8000
    blocked_topics: list[str] = []


# ---- 内存存储 ----

_policy_rules: dict[str, dict] = {
    "policy_001": {
        "id": "policy_001",
        "name": "默认读取规则",
        "description": "允许所有用户执行 READ 级别的工具",
        "permission": "READ",
        "effect": "allow",
        "resources": ["*"],
        "conditions": {},
        "enabled": True,
        "priority": 100,
    },
    "policy_002": {
        "id": "policy_002",
        "name": "写入需审批",
        "description": "WRITE 级别工具需要人工审批",
        "permission": "WRITE",
        "effect": "deny",
        "resources": ["*"],
        "conditions": {"require_approval": True},
        "enabled": True,
        "priority": 90,
    },
    "policy_003": {
        "id": "policy_003",
        "name": "高风险操作限制",
        "description": "HIGH_RISK 级别仅限管理员",
        "permission": "HIGH_RISK",
        "effect": "deny",
        "resources": ["*"],
        "conditions": {"role": "admin"},
        "enabled": True,
        "priority": 80,
    },
}

_security_events: list[dict] = [
    {
        "id": "evt_001",
        "event_type": "injection_detected",
        "severity": "high",
        "description": "检测到疑似 Prompt Injection 攻击尝试",
        "source": "input_security",
        "user_id": "anonymous",
        "details": {"pattern": "ignore previous instructions", "blocked": True},
        "created_at": "2024-01-15T10:23:45Z",
    },
    {
        "id": "evt_002",
        "event_type": "policy_violation",
        "severity": "medium",
        "description": "策略违规：非管理员尝试执行高风险操作",
        "source": "policy_engine",
        "user_id": "user_01",
        "details": {"tool": "database_write", "permission": "HIGH_RISK"},
        "created_at": "2024-01-15T11:45:00Z",
    },
    {
        "id": "evt_003",
        "event_type": "data_leakage_detected",
        "severity": "high",
        "description": "输出中检测到疑似敏感数据",
        "source": "output_guard",
        "user_id": "user_02",
        "details": {"type": "api_key", "masked": True},
        "created_at": "2024-01-16T09:12:30Z",
    },
]


# ---- 策略管理 ----

@router.get("/policies", summary="策略规则列表")
async def list_policies(enabled: bool | None = None):
    """获取所有安全策略规则。"""
    rules = list(_policy_rules.values())
    if enabled is not None:
        rules = [r for r in rules if r["enabled"] == enabled]
    rules.sort(key=lambda r: r["priority"])

    return {"policies": [PolicyRule(**r) for r in rules], "total": len(rules)}


@router.post("/policies", summary="创建策略规则")
async def create_policy(req: PolicyRuleCreate):
    """创建新的安全策略规则。"""
    policy_id = f"policy_{len(_policy_rules) + 1:03d}"
    rule = {
        "id": policy_id,
        **req.model_dump(),
        "enabled": True,
    }
    _policy_rules[policy_id] = rule
    return PolicyRule(**rule)


@router.get("/policies/{policy_id}", summary="策略规则详情")
async def get_policy(policy_id: str):
    """获取指定策略规则详情。"""
    rule = _policy_rules.get(policy_id)
    if not rule:
        raise HTTPException(status_code=404, detail=f"策略 {policy_id} 不存在")
    return PolicyRule(**rule)


@router.put("/policies/{policy_id}", summary="更新策略规则")
async def update_policy(policy_id: str, req: PolicyRuleCreate):
    """更新策略规则。"""
    if policy_id not in _policy_rules:
        raise HTTPException(status_code=404, detail=f"策略 {policy_id} 不存在")

    _policy_rules[policy_id].update(req.model_dump())
    return PolicyRule(**_policy_rules[policy_id])


@router.delete("/policies/{policy_id}", summary="删除策略规则")
async def delete_policy(policy_id: str):
    """删除策略规则。"""
    if policy_id not in _policy_rules:
        raise HTTPException(status_code=404, detail=f"策略 {policy_id} 不存在")
    del _policy_rules[policy_id]
    return {"message": "策略已删除"}


@router.post("/policies/{policy_id}/toggle", summary="开关策略")
async def toggle_policy(policy_id: str, enabled: bool = True):
    """启用或禁用策略规则。"""
    rule = _policy_rules.get(policy_id)
    if not rule:
        raise HTTPException(status_code=404, detail=f"策略 {policy_id} 不存在")
    rule["enabled"] = enabled
    return PolicyRule(**rule)


# ---- 安全事件 ----

@router.get("/events", summary="安全事件列表")
async def list_security_events(
    event_type: str | None = None,
    severity: str | None = None,
    source: str | None = None,
    limit: int = 50,
    page: int = 1,
):
    """查询安全事件日志。"""
    events = _security_events.copy()

    if event_type:
        events = [e for e in events if e["event_type"] == event_type]
    if severity:
        events = [e for e in events if e["severity"] == severity]
    if source:
        events = [e for e in events if e["source"] == source]

    total = len(events)
    start = (page - 1) * limit
    end = start + limit

    return {
        "events": events[start:end],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("/events/summary", summary="安全事件汇总")
async def security_events_summary():
    """获取安全事件统计汇总。"""
    by_type: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_source: dict[str, int] = {}

    for e in _security_events:
        by_type[e["event_type"]] = by_type.get(e["event_type"], 0) + 1
        by_severity[e["severity"]] = by_severity.get(e["severity"], 0) + 1
        by_source[e["source"]] = by_source.get(e["source"], 0) + 1

    return {
        "total_events": len(_security_events),
        "by_type": by_type,
        "by_severity": by_severity,
        "by_source": by_source,
        "critical_count": sum(1 for e in _security_events if e["severity"] == "critical"),
        "high_count": sum(1 for e in _security_events if e["severity"] == "high"),
    }


@router.get("/events/{event_id}", summary="安全事件详情")
async def get_security_event(event_id: str):
    """获取安全事件详细信息。"""
    for e in _security_events:
        if e["id"] == event_id:
            return e
    raise HTTPException(status_code=404, detail=f"安全事件 {event_id} 不存在")


# ---- 防护配置 ----

# 运行时防护配置（内存态，PUT 后立即生效并被注入测试/输入 guard 读取）
_guardrail_config = GuardrailConfig()


@router.get("/guardrails", summary="防护配置")
async def get_guardrails():
    """获取输入输出防护配置。"""
    return _guardrail_config


@router.put("/guardrails", summary="更新防护配置")
async def update_guardrails(config: GuardrailConfig):
    """更新输入输出防护配置（运行时立即生效）。"""
    global _guardrail_config
    _guardrail_config = config
    return {"message": "防护配置已更新", "config": config}


# ---- 安全测试 ----

@router.post("/test/prompt-injection", summary="Prompt 注入测试")
async def test_prompt_injection(payload: str):
    """测试输入是否包含 Prompt Injection 攻击（调用真实双语 InputSecurityGuard）。"""
    from app.security.input_security import InputSecurityGuard

    # 遵循防护开关：关闭时直接放行，不做检测
    if not _guardrail_config.prompt_injection_detection:
        return {
            "safe": True,
            "detected_patterns": [],
            "risk_level": "low",
            "blocked": False,
            "reason": "注入检测已在防护配置中关闭",
        }

    guard = InputSecurityGuard()
    result = guard.check(payload)

    detected = list(result.matched_keywords) + list(result.matched_patterns)
    is_safe = not result.detected

    # 检测到注入时，写入一条真实安全事件（让事件列表不再是硬编码）
    if result.detected:
        evt = {
            "id": f"evt_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            "event_type": "injection_detected",
            "severity": result.severity,
            "description": f"注入测试命中: {result.reason}",
            "source": "prompt_injection_test",
            "user_id": "anonymous",
            "details": {
                "matched_keywords": result.matched_keywords,
                "matched_patterns": result.matched_patterns,
                "score": result.score,
                "blocked": True,
            },
            "created_at": datetime.utcnow().isoformat() + "Z",
        }
        _security_events.insert(0, evt)

    return {
        "safe": is_safe,
        "detected_patterns": detected,
        "risk_level": result.severity,
        "blocked": not is_safe,
        "reason": result.reason,
        "score": result.score,
    }


@router.get("/owasp-top10", summary="OWASP LLM Top 10")
async def owasp_top10():
    """OWASP LLM Top 10 安全风险清单及防护状态。"""
    owasp = [
        {"id": "LLM01", "name": "提示注入 (Prompt Injection)", "status": "covered"},
        {"id": "LLM02", "name": "不安全的输出处理", "status": "covered"},
        {"id": "LLM03", "name": "训练数据投毒", "status": "partial"},
        {"id": "LLM04", "name": "模型拒绝服务", "status": "partial"},
        {"id": "LLM05", "name": "供应链漏洞", "status": "planned"},
        {"id": "LLM06", "name": "敏感信息泄露", "status": "covered"},
        {"id": "LLM07", "name": "不安全的插件设计", "status": "covered"},
        {"id": "LLM08", "name": "过度代理 (Excessive Agency)", "status": "covered"},
        {"id": "LLM09", "name": "过度依赖", "status": "planned"},
        {"id": "LLM10", "name": "模型盗窃", "status": "planned"},
    ]

    covered = sum(1 for o in owasp if o["status"] == "covered")
    return {
        "owasp_top10": owasp,
        "coverage": {
            "covered": covered,
            "partial": sum(1 for o in owasp if o["status"] == "partial"),
            "planned": sum(1 for o in owasp if o["status"] == "planned"),
        },
    }
