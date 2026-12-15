"""Langfuse Public API 代理。

不直接暴露凭证给前端，由后端用 config.yaml 中的凭证代请求，
把 Token 用量 / 成本数据归一化后返回给管理后台。

文档: https://langfuse.com/docs/api-reference
"""

from __future__ import annotations

import json
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)

_TIMEOUT = 15.0


def _client() -> httpx.Client | None:
    """构建带 Basic Auth 的 httpx 客户端；未配置凭证时返回 None。"""
    lf = get_settings().observability.langfuse
    if not (lf.enabled and lf.public_key and lf.secret_key):
        return None
    return httpx.Client(
        base_url=lf.host.rstrip("/"),
        auth=(lf.public_key, lf.secret_key),
        timeout=_TIMEOUT,
    )


def get_dashboard_url() -> str:
    """Langfuse 控制台首页地址（供前端跳转外链）。"""
    return get_settings().observability.langfuse.host.rstrip("/")


def health() -> dict[str, Any]:
    """检查 Langfuse 连通性与凭证有效性。"""
    http = _client()
    if http is None:
        return {"configured": False, "reachable": False, "detail": "Langfuse 未在 config.yaml 中配置"}
    try:
        resp = http.get("/api/public/health")
        resp.raise_for_status()
        return {"configured": True, "reachable": True, "detail": resp.json()}
    except Exception as e:
        return {"configured": True, "reachable": False, "detail": str(e)}


def usage_summary(days: int = 7) -> dict[str, Any]:
    """汇总最近 N 天的 Token 用量与成本。

    返回归一化结构（兼容 Langfuse 响应字段大小写差异）：
    {
      "configured": bool,
      "days": int,
      "start_date": ISO8601,
      "end_date": ISO8601,
      "total_prompt_tokens": int,
      "total_completion_tokens": int,
      "total_tokens": int,
      "total_cost": float,
      "models": [{"model": str, "prompt_tokens": int, "completion_tokens": int,
                  "total_tokens": int, "cost": float}],
      "dashboard_url": str,
    }
    """
    http = _client()
    if http is None:
        return {"configured": False, "days": days, "models": []}

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)

    # Langfuse v2 Metrics API（新组织仅支持 v2）
    query = {
        "view": "observations",
        "metrics": [
            {"measure": "totalCost", "aggregation": "sum"},
            {"measure": "totalTokens", "aggregation": "sum"},
            {"measure": "inputTokens", "aggregation": "sum"},
            {"measure": "outputTokens", "aggregation": "sum"},
        ],
        "groups": [{"field": "model", "type": "categorical"}],
        "fromTimestamp": start.isoformat(),
        "toTimestamp": end.isoformat(),
    }
    url = "/api/public/v2/metrics?query=" + urllib.parse.quote(json.dumps(query))

    try:
        resp = http.get(url)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning(f"[LangfuseClient] 查询用量失败: {e}")
        return {
            "configured": True,
            "reachable": False,
            "days": days,
            "models": [],
            "detail": str(e),
            "dashboard_url": get_dashboard_url(),
        }

    # 归一化响应：data 为按 model 分组的行数组，键为 {aggregation}_{measure}
    rows = data.get("data") or []
    total_prompt = total_completion = total_tokens = 0
    total_cost = 0.0
    models: list[dict[str, Any]] = []
    for row in rows:
        prompt = row.get("sum_inputTokens") or 0
        completion = row.get("sum_outputTokens") or 0
        total = row.get("sum_totalTokens") or (prompt + completion)
        cost = row.get("sum_totalCost") or 0.0
        model_name = row.get("model")
        total_prompt += prompt
        total_completion += completion
        total_tokens += total
        total_cost += cost
        if model_name:  # 仅保留有模型名的行作为明细
            models.append({
                "model": model_name,
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": total,
                "cost": round(cost, 6),
            })

    return {
        "configured": True,
        "reachable": True,
        "days": days,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "total_prompt_tokens": total_prompt,
        "total_completion_tokens": total_completion,
        "total_tokens": total_tokens,
        "total_cost": round(total_cost, 6),
        "models": models,
        "dashboard_url": get_dashboard_url(),
    }
