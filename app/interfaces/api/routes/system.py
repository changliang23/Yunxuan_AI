"""系统信息路由。"""

from __future__ import annotations

import importlib.metadata

from fastapi import APIRouter

from app.config import get_settings

router = APIRouter()


@router.get("/health", summary="健康检查")
async def health_check():
    """服务健康检查端点。"""
    return {
        "status": "healthy",
        "service": "yunxuan-ai-engineering",
    }


@router.get("/info", summary="系统信息")
async def system_info():
    """获取平台基本信息、版本、配置概览。"""
    settings = get_settings()

    # 尝试获取版本
    version = "1.0.0"
    try:
        version = importlib.metadata.version("yunxuan-ai-engineering")
    except importlib.metadata.PackageNotFoundError:
        pass

    return {
        "name": "云萱 AI 原生工程平台",
        "version": version,
        "architecture": {
            "layers": [
                "Application Layer (应用层)",
                "Agent Layer (Agent 层)",
                "Tool Plane (工具平面 - 6层管道)",
                "Context Layer (上下文层 - RAG)",
                "Security Layer (安全层)",
                "State Layer (状态层)",
                "Infrastructure Layer (基础设施层)",
            ],
            "agents": [
                "Supervisor (监督协调)",
                "Requirement Analyst (需求分析)",
                "Architect (架构设计)",
                "Developer (开发实现)",
                "Tester (测试验证)",
                "Evaluator (质量评估)",
                "Security Officer (安全审查)",
            ],
        },
        "llm": {
            "provider": settings.llm.provider,
            "model": settings.llm.model,
            "temperature": settings.llm.temperature,
        },
        "workflow": {
            "hitl_requirement_check": settings.workflow.hitl_requirement_check,
            "hitl_decomposition_check": settings.workflow.hitl_decomposition_check,
            "hitl_test_cases_check": settings.workflow.hitl_test_cases_check,
            "hitl_final_check": settings.workflow.hitl_final_check,
        },
        "observability": {
            "tracing_enabled": settings.observability.tracing_enabled,
            "tracing_backend": settings.observability.tracing_backend,
        },
        "integrations": {
            "jira": bool(settings.integrations.jira.base_url),
            "confluence": settings.integrations.confluence.enabled,
            "zentao": settings.integrations.zentao.enabled,
        },
    }


@router.get("/config", summary="配置概览（脱敏）")
async def config_overview():
    """获取脱敏后的配置概览，敏感字段以 *** 显示。"""
    settings = get_settings()

    def mask(value: str) -> str:
        if not value:
            return value
        if len(value) <= 4:
            return "***"
        return f"{value[:2]}***{value[-2:]}"

    return {
        "llm": {
            "provider": settings.llm.provider,
            "base_url": settings.llm.base_url,
            "api_key": mask(settings.llm.api_key),
            "model": settings.llm.model,
        },
        "embedding": {
            "provider": settings.embedding.provider,
            "model": settings.embedding.model,
            "dimension": settings.embedding.dimension,
        },
        "database": {
            "url": settings.database.url,
            "echo": settings.database.echo,
        },
        "vector_store": {
            "provider": settings.vector_store.provider,
            "default_collection": settings.vector_store.default_collection,
        },
        "sandbox": {
            "enabled": settings.sandbox.enabled,
            "runtime": settings.sandbox.runtime,
            "cpu_limit": settings.sandbox.cpu_limit,
            "memory_limit_mb": settings.sandbox.memory_limit_mb,
        },
        "pipeline": {
            "push_threshold": settings.pipeline.push_threshold,
            "max_fix_iterations": settings.pipeline.max_fix_iterations,
        },
    }
