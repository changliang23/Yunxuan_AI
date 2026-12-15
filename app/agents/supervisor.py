"""Supervisor Agent —— 多 Agent 编排器。

基于 LangGraph 的 StateGraph 实现 7 Specialist 的流水线编排。
同时保留纯 Python 状态机作为 fallback（当 langgraph 不可用时）。

工作流阶段顺序：
  requirement → developer → tester → debugger → evaluator → security → release → done

支持：
- 自动流转
- 条件分支（如测试失败回到 debugger）
- 人工检查点
- 最大迭代次数限制
"""

from __future__ import annotations

import uuid
from typing import Any

from app.logging_config import get_logger

from .specialists import (
    DebuggerAgent,
    DeveloperAgent,
    EvaluatorAgent,
    ReleaseAgent,
    RequirementAgent,
    SecurityAgent,
    TesterAgent,
)
from .state import AgentState

logger = get_logger(__name__)

# 阶段顺序
STAGE_ORDER = [
    "requirement",
    "developer",
    "tester",
    "debugger",
    "evaluator",
    "security",
    "release",
    "done",
]

# 各阶段对应的 Specialist Agent 类
STAGE_AGENTS: dict[str, type] = {
    "requirement": RequirementAgent,
    "developer": DeveloperAgent,
    "tester": TesterAgent,
    "debugger": DebuggerAgent,
    "evaluator": EvaluatorAgent,
    "security": SecurityAgent,
    "release": ReleaseAgent,
}


def _langgraph_available() -> bool:
    """检查 LangGraph 是否可用。"""
    try:
        import langgraph  # noqa: F401
        return True
    except ImportError:
        return False


class SupervisorAgent:
    """Supervisor Agent —— 多 Agent 工作流编排器。

    优先使用 LangGraph 实现（当 langgraph 可用时），
    否则自动降级为纯 Python 状态机实现。

    负责：
    1. 管理全局 AgentState
    2. 按阶段调度 Specialist Agent
    3. 处理条件分支和回退
    4. 管理人工检查点
    5. 控制迭代次数
    """

    def __init__(
        self,
        max_iterations: int = 10,
        human_checkpoints: dict[str, bool] | None = None,
        use_langgraph: bool | None = None,
    ) -> None:
        self.max_iterations = max_iterations
        self.human_checkpoints = human_checkpoints or {}
        self._agents: dict[str, Any] = {}
        self._init_agents()

        # 决定是否使用 LangGraph
        self.use_langgraph = use_langgraph if use_langgraph is not None else _langgraph_available()
        self._graph = None  # LangGraph CompiledGraph（懒加载）

        if self.use_langgraph:
            logger.info("Supervisor 使用 LangGraph 作为编排引擎")
        else:
            logger.info("Supervisor 使用纯 Python 状态机（LangGraph 不可用）")

    def _init_agents(self) -> None:
        """初始化所有 Specialist Agent。"""
        for stage, agent_cls in STAGE_AGENTS.items():
            self._agents[stage] = agent_cls()

    def _get_agent(self, stage: str):
        return self._agents.get(stage)

    # ---- 公开 API ----

    def run(self, user_request: str, **kwargs) -> AgentState:
        """同步运行整个工作流。

        Args:
            user_request: 用户原始需求
            **kwargs: 额外的状态初始化参数

        Returns:
            最终 AgentState
        """
        state = AgentState(
            task_id=str(uuid.uuid4()),
            session_id=str(uuid.uuid4()),
            user_request=user_request,
            current_stage="requirement",
            **kwargs,
        )

        logger.info(f"Supervisor 启动，task_id={state.task_id}")
        logger.info(f"用户需求: {user_request[:100]}...")

        if self.use_langgraph:
            return self._run_langgraph(state)
        else:
            return self._run_fallback(state)

    async def arun(self, user_request: str, **kwargs) -> AgentState:
        """异步运行整个工作流。"""
        state = AgentState(
            task_id=str(uuid.uuid4()),
            session_id=str(uuid.uuid4()),
            user_request=user_request,
            **kwargs,
        )

        logger.info(f"Supervisor [async] 启动，task_id={state.task_id}")

        if self.use_langgraph:
            return await self._arun_langgraph(state)
        else:
            return await self._arun_fallback(state)

    # ============================================================
    #  LangGraph 实现（优先）
    # ============================================================

    def _build_graph(self):
        """构建 LangGraph StateGraph。"""
        from langgraph.graph import StateGraph, END

        # 用 dict 作为 graph state（与 AgentState 互相转换）
        graph = StateGraph(dict)

        # ---- 节点 ----
        for stage, agent_cls in STAGE_AGENTS.items():
            agent = self._agents[stage]
            graph.add_node(stage, self._make_node_fn(stage, agent))

        # ---- 边 ----
        # 起点
        graph.set_entry_point("requirement")

        # 线性边
        graph.add_edge("requirement", "developer")
        graph.add_edge("evaluator", "security")
        graph.add_edge("security", "release")
        graph.add_edge("release", END)

        # 条件边：tester → debugger（测试失败时）或 evaluator（测试通过时）
        graph.add_conditional_edges(
            "tester",
            self._router_after_tester,
            {
                "debugger": "debugger",
                "evaluator": "evaluator",
            },
        )

        # 条件边：debugger → tester（修复后重测）或 evaluator（无法修复）
        graph.add_conditional_edges(
            "debugger",
            self._router_after_debugger,
            {
                "tester": "tester",
                "evaluator": "evaluator",
            },
        )

        # 条件边：developer 后的安全回退（暂不需要，直接到 tester）
        graph.add_edge("developer", "tester")

        return graph.compile()

    def _make_node_fn(self, stage: str, agent):
        """创建 LangGraph 节点函数。"""
        def node_fn(state: dict) -> dict:
            """节点执行函数，返回更新的 state 字段。"""
            import asyncio
            logger.info(f"[LangGraph] 执行阶段: {stage} (iteration={state.get('iteration_count', 0)})")
            try:
                update = asyncio.run(agent.run(state))
                return update
            except Exception as e:
                logger.error(f"[LangGraph] 阶段 {stage} 执行失败: {e}")
                return {"status": "failed", "error": str(e)}
        return node_fn

    def _router_after_tester(self, state: dict) -> str:
        """tester 之后的路由决策。"""
        tester_state = state.get("tester", {})
        failed_count = tester_state.get("failed_count", 0) if isinstance(tester_state, dict) else 0
        debug_state = state.get("debugger", {})
        fix_iterations = debug_state.get("fix_iterations", 0) if isinstance(debug_state, dict) else 0

        if failed_count > 0 and fix_iterations < 3:
            logger.info(f"测试有 {failed_count} 个失败，进入 debugger 阶段")
            return "debugger"
        return "evaluator"

    def _router_after_debugger(self, state: dict) -> str:
        """debugger 之后的路由决策。"""
        debug_state = state.get("debugger", {})
        remaining = debug_state.get("remaining_issues", 0) if isinstance(debug_state, dict) else 0

        if remaining > 0:
            logger.info("仍有未解决问题，回到 tester 阶段")
            return "tester"
        return "evaluator"

    def _run_langgraph(self, state: AgentState) -> AgentState:
        """用 LangGraph 同步运行。"""
        if self._graph is None:
            self._graph = self._build_graph()

        initial_state = state.model_dump()
        result = self._graph.invoke(initial_state)

        # 转回 AgentState
        final_state = AgentState(**result)
        final_state.status = "completed" if final_state.status == "in_progress" else final_state.status

        logger.info(
            f"Supervisor [LangGraph] 结束，task_id={final_state.task_id}, "
            f"status={final_state.status}"
        )
        return final_state

    async def _arun_langgraph(self, state: AgentState) -> AgentState:
        """用 LangGraph 异步运行。"""
        if self._graph is None:
            self._graph = self._build_graph()

        initial_state = state.model_dump()
        result = await self._graph.ainvoke(initial_state)

        final_state = AgentState(**result)
        final_state.status = "completed" if final_state.status == "in_progress" else final_state.status

        logger.info(
            f"Supervisor [LangGraph async] 结束，task_id={final_state.task_id}, "
            f"status={final_state.status}"
        )
        return final_state

    # ============================================================
    #  Fallback：纯 Python 状态机（LangGraph 不可用时）
    # ============================================================

    def _run_fallback(self, state: AgentState) -> AgentState:
        """纯 Python 状态机同步运行。"""
        while state.current_stage != "done" and state.status == "in_progress":
            if state.iteration_count >= self.max_iterations:
                state.status = "failed"
                state.error = f"达到最大迭代次数 {self.max_iterations}"
                logger.warning(state.error)
                break

            self._run_stage_fallback(state)

        logger.info(
            f"Supervisor [fallback] 结束，task_id={state.task_id}, "
            f"status={state.status}, stage={state.current_stage}"
        )
        return state

    async def _arun_fallback(self, state: AgentState) -> AgentState:
        """纯 Python 状态机异步运行。"""
        while state.current_stage != "done" and state.status == "in_progress":
            if state.iteration_count >= self.max_iterations:
                state.status = "failed"
                state.error = f"达到最大迭代次数 {self.max_iterations}"
                break

            await self._arun_stage_fallback(state)

        logger.info(
            f"Supervisor [fallback async] 结束，task_id={state.task_id}, "
            f"status={state.status}"
        )
        return state

    def _run_stage_fallback(self, state: AgentState) -> None:
        """执行单个阶段（同步 fallback）。"""
        stage = state.current_stage
        logger.info(f"执行阶段: {stage} (iteration={state.iteration_count})")

        agent = self._get_agent(stage)
        if agent is None:
            if stage == "done":
                state.status = "completed"
                return
            state.status = "failed"
            state.error = f"未知阶段: {stage}"
            return

        try:
            import asyncio
            update = asyncio.run(agent.run(state.model_dump()))
            self._apply_update(state, update)
        except Exception as e:
            logger.error(f"阶段 {stage} 执行失败: {e}")
            state.status = "failed"
            state.error = str(e)
            return

        next_stage = self._decide_next_stage(state)
        state.advance_stage(next_stage)

    async def _arun_stage_fallback(self, state: AgentState) -> None:
        """执行单个阶段（异步 fallback）。"""
        stage = state.current_stage
        logger.info(f"[async] 执行阶段: {stage} (iteration={state.iteration_count})")

        agent = self._get_agent(stage)
        if agent is None:
            if stage == "done":
                state.status = "completed"
                return
            state.status = "failed"
            state.error = f"未知阶段: {stage}"
            return

        try:
            update = await agent.run(state.model_dump())
            self._apply_update(state, update)
        except Exception as e:
            logger.error(f"阶段 {stage} 执行失败: {e}")
            state.status = "failed"
            state.error = str(e)
            return

        next_stage = self._decide_next_stage(state)
        state.advance_stage(next_stage)

    # ============================================================
    #  共享：状态更新
    # ============================================================

    @staticmethod
    def _apply_update(state: AgentState, update: dict[str, Any]) -> None:
        """将更新字典应用到 state，正确处理子状态对象。"""
        from .state import (
            RequirementState, DeveloperState, TesterState,
            DebuggerState, EvaluatorState, SecurityState, ReleaseState,
        )
        state_classes = {
            "requirement": RequirementState,
            "developer": DeveloperState,
            "tester": TesterState,
            "debugger": DebuggerState,
            "evaluator": EvaluatorState,
            "security": SecurityState,
            "release": ReleaseState,
        }
        for key, value in update.items():
            if not hasattr(state, key):
                continue
            # 如果是子状态且 value 是 dict，转为对应的 state 对象
            if key in state_classes and isinstance(value, dict):
                existing = getattr(state, key)
                # 合并到现有对象
                for k, v in value.items():
                    if hasattr(existing, k):
                        setattr(existing, k, v)
            else:
                setattr(state, key, value)

    # ============================================================
    #  共享：阶段流转决策
    # ============================================================

    def _decide_next_stage(self, state: AgentState) -> str:
        """根据当前状态决定下一阶段（fallback 用，LangGraph 用 router）。"""
        current = state.current_stage

        # 标准线性流转
        next_idx = STAGE_ORDER.index(current) + 1
        if next_idx >= len(STAGE_ORDER):
            return "done"
        next_stage = STAGE_ORDER[next_idx]

        # 条件分支：tester → debugger（有失败时）
        if current == "tester":
            tester = state.tester
            if tester.failed_count > 0 and state.debugger.fix_iterations < 3:
                logger.info(f"测试有 {tester.failed_count} 个失败，进入 debugger 阶段")
                return "debugger"

        # 条件分支：debugger → tester（修复后重新测试）
        if current == "debugger":
            if state.debugger.remaining_issues > 0:
                logger.info("仍有未解决问题，回到 tester 阶段")
                return "tester"

        # 条件分支：security → developer（有高危问题时）
        if current == "security":
            sec = state.security
            if sec.critical_count > 0 or sec.high_count > 0:
                logger.warning(
                    f"发现 {sec.critical_count} 个严重 / {sec.high_count} 个高危问题，"
                    f"回到 developer 阶段修复"
                )
                if state.iteration_count < self.max_iterations - 2:
                    return "developer"

        # 检查人工检查点
        if self._is_human_checkpoint(next_stage, state):
            logger.info(f"人工检查点: {next_stage}，等待审批")
            state.pending_approvals.append(
                {"checkpoint": next_stage, "status": "pending"}
            )
            # 简化：自动通过（实际需要 HITL 界面）
            state.approved_checkpoints.append(next_stage)

        return next_stage

    def _is_human_checkpoint(self, stage: str, state: AgentState) -> bool:
        """判断是否需要人工检查点。"""
        checkpoint_map = {
            "developer": "before_code_complete",
            "security": "before_security_pass",
            "release": "before_git_push",
            "done": "before_production_deploy",
        }
        key = checkpoint_map.get(stage)
        if not key:
            return False
        return self.human_checkpoints.get(key, False)

    # ---- 便捷方法 ----

    def get_stage_status(self, state: AgentState) -> dict[str, Any]:
        """获取各阶段完成状态。"""
        return {
            "current_stage": state.current_stage,
            "stage_history": state.stage_history,
            "iteration_count": state.iteration_count,
            "status": state.status,
            "use_langgraph": self.use_langgraph,
        }
