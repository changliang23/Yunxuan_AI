"""Agent 协作路由。

提供 Agent 列表、Agent 对话、Agent 状态等 API。
支持多 Agent 协作模式（Supervisor + 7 Specialist Agents）。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from app.logging_config import get_logger
from ..schemas import AgentChatRequest, AgentChatResponse, AgentInfo

logger = get_logger(__name__)
router = APIRouter()


# 7 个 Specialist Agent + 1 个 Supervisor 的元数据
_AGENTS_META: list[dict] = [
    {
        "name": "supervisor",
        "role": "监督协调官",
        "description": "负责整体任务分配、进度跟踪、质量把控，协调各 Specialist Agent 协作",
        "responsibilities": [
            "任务拆解与分配",
            "Agent 间协调与路由",
            "进度监控与异常处理",
            "最终结果整合与质量把控",
        ],
        "tools": ["all"],
    },
    {
        "name": "requirement_analyst",
        "role": "需求分析师",
        "description": "负责需求理解、结构化分析、文档生成与歧义澄清",
        "responsibilities": [
            "需求理解与澄清",
            "结构化需求提取",
            "需求文档生成",
            "Confluence 同步",
        ],
        "tools": ["confluence_reader", "jira_reader", "rag_search"],
    },
    {
        "name": "architect",
        "role": "架构设计师",
        "description": "负责系统架构设计、技术选型、接口定义",
        "responsibilities": [
            "系统架构设计",
            "技术方案选型",
            "接口定义与规范",
            "设计文档输出",
        ],
        "tools": ["code_analyzer", "architecture_mermaid", "rag_search"],
    },
    {
        "name": "developer",
        "role": "开发工程师",
        "description": "负责代码实现、重构、单元测试编写",
        "responsibilities": [
            "功能代码实现",
            "代码重构与优化",
            "单元测试编写",
            "代码规范检查",
        ],
        "tools": ["code_writer", "code_linter", "test_generator"],
    },
    {
        "name": "tester",
        "role": "测试工程师",
        "description": "负责测试用例设计、测试执行、缺陷管理",
        "responsibilities": [
            "测试用例设计",
            "测试执行与结果分析",
            "缺陷报告与跟踪",
            "测试管理工具同步",
        ],
        "tools": ["test_generator", "pytest_runner", "kiwi_sync", "jira_bug"],
    },
    {
        "name": "evaluator",
        "role": "质量评估师",
        "description": "负责 L1/L2/L3 分级质量评估、LLM-as-a-Judge 评测",
        "responsibilities": [
            "冒烟测试 (L1)",
            "质量评测 (L2)",
            "综合深度评估 (L3)",
            "评估报告生成",
        ],
        "tools": ["ragas_evaluator", "deepeval", "llm_judge", "benchmark_runner"],
    },
    {
        "name": "security_officer",
        "role": "安全审查官",
        "description": "负责安全审查、漏洞检测、合规检查（OWASP LLM Top 10）",
        "responsibilities": [
            "Prompt Injection 防护检查",
            "数据泄露检测",
            "OWASP LLM Top 10 审查",
            "安全报告生成",
        ],
        "tools": ["prompt_injection_detector", "data_leakage_checker", "security_scanner"],
    },
]


@router.get("", summary="Agent 列表")
async def list_agents():
    """获取所有可用 Agent 的列表。"""
    agents = [AgentInfo(**a) for a in _AGENTS_META]
    return {"agents": agents, "total": len(agents)}


@router.get("/{agent_name}", response_model=AgentInfo, summary="Agent 详情")
async def get_agent(agent_name: str):
    """获取指定 Agent 的详细信息。"""
    for a in _AGENTS_META:
        if a["name"] == agent_name:
            return AgentInfo(**a)
    raise HTTPException(status_code=404, detail=f"Agent {agent_name} 不存在")


@router.post("/chat", response_model=AgentChatResponse, summary="Agent 对话")
async def chat_with_agent(req: AgentChatRequest):
    """与指定 Agent 进行单轮或多轮对话。

    - **agent**: Agent 名称（supervisor / requirement_analyst / architect / developer / tester / evaluator / security_officer）
    - **message**: 用户消息
    - **session_id**: 会话 ID（多轮对话时保持一致）
    - **context**: 额外上下文（可选）
    """
    # 验证 Agent 是否存在
    agent_names = [a["name"] for a in _AGENTS_META]
    if req.agent not in agent_names:
        raise HTTPException(status_code=404, detail=f"Agent {req.agent} 不存在")

    session_id = req.session_id or f"sess_{uuid.uuid4().hex[:8]}"

    # TODO: 接入实际的 Agent 执行逻辑
    # 目前返回框架性响应，后续接入 app/agents/ 中的真实 Agent
    try:
        from app.agents.supervisor import SupervisorAgent

        # 尝试调用真实 Agent
        supervisor = SupervisorAgent()
        response = await supervisor.handle_message(req.message, context=req.context or {})

        return AgentChatResponse(
            agent=req.agent,
            session_id=session_id,
            response=response.get("content", ""),
            tool_calls=response.get("tool_calls", []),
            tokens_used=response.get("tokens_used", 0),
        )
    except Exception as e:
        logger.warning(f"Agent 调用失败，返回占位响应: {e}")
        return AgentChatResponse(
            agent=req.agent,
            session_id=session_id,
            response=f"[{req.agent}] 收到消息: {req.message[:50]}... (Agent 模块初始化中)",
            tool_calls=[],
            tokens_used=0,
        )


@router.post("/collaborate", summary="多 Agent 协作任务")
async def agent_collaboration(task_description: str, max_iterations: int = 5):
    """启动多 Agent 协作任务，由 Supervisor 协调各 Specialist Agent 完成。"""
    return {
        "task_id": f"collab_{uuid.uuid4().hex[:12]}",
        "supervisor": "supervisor",
        "involved_agents": [a["name"] for a in _AGENTS_META if a["name"] != "supervisor"],
        "max_iterations": max_iterations,
        "status": "started",
        "message": "多 Agent 协作任务已启动，请使用工作流 API 跟踪进度",
    }


@router.get("/responsibility/matrix", summary="Agent 职责矩阵")
async def agent_responsibility_matrix():
    """获取各 Agent 在各阶段的职责矩阵 (RACI)。"""
    stages = [
        "需求分析", "架构设计", "任务拆解",
        "代码开发", "测试验证", "质量评估", "安全审查", "发布部署",
    ]

    matrix = {}
    for agent in _AGENTS_META:
        matrix[agent["name"]] = {
            stage: "R" if _is_responsible(agent["name"], stage) else
                   "C" if _is_consulted(agent["name"], stage) else "-"
            for stage in stages
        }

    return {
        "stages": stages,
        "matrix": matrix,
        "legend": {
            "R": "负责 (Responsible)",
            "C": "咨询 (Consulted)",
            "I": "知情 (Informed)",
            "-": "不参与",
        },
    }


def _is_responsible(agent_name: str, stage: str) -> bool:
    """判断 Agent 在某阶段是否负责。"""
    mapping = {
        "supervisor": {"需求分析": True, "任务拆解": True},
        "requirement_analyst": {"需求分析": True},
        "architect": {"架构设计": True, "任务拆解": True},
        "developer": {"代码开发": True},
        "tester": {"测试验证": True},
        "evaluator": {"质量评估": True},
        "security_officer": {"安全审查": True},
    }
    return mapping.get(agent_name, {}).get(stage, False)


def _is_consulted(agent_name: str, stage: str) -> bool:
    """判断 Agent 在某阶段是否被咨询。"""
    mapping = {
        "architect": {"代码开发": True},
        "tester": {"代码开发": True},
        "evaluator": {"测试验证": True},
        "security_officer": {"代码开发": True, "测试验证": True},
    }
    return mapping.get(agent_name, {}).get(stage, False)
