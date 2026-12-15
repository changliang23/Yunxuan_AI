"""Tracer —— 全链路追踪。

4 个统一 ID：
- trace_id: 全局追踪 ID
- workflow_id: 工作流 ID
- session_id: 用户会话 ID
- user_id: 用户 ID

12 种追踪类型：
- llm_call: LLM 调用
- tool_call: 工具调用
- tool_result: 工具返回
- agent_step: Agent 步骤
- rag_query: RAG 查询
- approval: 审批操作
- security_event: 安全事件
- stage_transition: 阶段流转
- checkpoint: 检查点
- evaluation: 评估执行
- error: 错误
- custom: 自定义

支持 4 种后端：
- noop: 空实现（不追踪）
- console: 控制台输出（默认，本地调试）
- langsmith: LangSmith（生产级追踪，LangChain 官方）
- langfuse: Langfuse（开源 LLM 可观测性平台）
- otel: OpenTelemetry（待实现）
"""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from typing import Any

from app.logging_config import get_logger
from app.models.base import PlatformBaseModel

logger = get_logger(__name__)

# span_type → LangSmith run_type 的映射
_SPAN_TYPE_TO_RUN_TYPE: dict[str, str] = {
    "llm_call": "llm",
    "tool_call": "tool",
    "tool_result": "tool",
    "agent_step": "chain",
    "rag_query": "retriever",
    "approval": "chain",
    "security_event": "chain",
    "stage_transition": "chain",
    "checkpoint": "chain",
    "evaluation": "chain",
    "error": "chain",
    "custom": "chain",
}


class TraceSpan(PlatformBaseModel):
    """追踪 span。"""
    span_id: str = ""
    trace_id: str = ""
    parent_id: str = ""
    workflow_id: str = ""
    session_id: str = ""
    user_id: str = ""

    span_type: str = "custom"  # 12 种类型之一
    name: str = ""
    status: str = "success"  # success / failed / blocked / pending

    start_time_ms: float = 0.0
    end_time_ms: float = 0.0
    duration_ms: float = 0.0

    input_snapshot: str = ""
    output_snapshot: str = ""
    metadata: dict[str, Any] = {}

    # 后端原生对象（LangSmith Run、Langfuse Span 等，用于后续操作）
    _backend_obj: Any = None


class _BaseBackend:
    """追踪后端基类。"""

    def start_span(self, span: TraceSpan) -> None:
        pass

    def end_span(self, span: TraceSpan) -> None:
        pass

    def flush(self) -> None:
        pass


class _ConsoleBackend(_BaseBackend):
    """控制台输出后端（本地调试用）。"""

    def start_span(self, span: TraceSpan) -> None:
        logger.debug(
            f"[TRACE] START {span.span_type} / {span.name} "
            f"(trace={span.trace_id[:8]}...)"
        )

    def end_span(self, span: TraceSpan) -> None:
        logger.debug(
            f"[TRACE] END   {span.span_type} / {span.name} "
            f"= {span.duration_ms}ms [{span.status}]"
        )


class _LangSmithBackend(_BaseBackend):
    """LangSmith 后端。

    使用 LangSmith SDK 的 RunTree 来构建追踪树，自动处理父子关系。
    """

    def __init__(self) -> None:
        self._client = None
        self._run_tree: dict[str, Any] = {}  # span_id -> RunTree
        self._init_client()

    def _init_client(self) -> None:
        try:
            from langsmith import Client
            self._client = Client()
            logger.info("[Tracer] LangSmith 后端初始化成功")
        except Exception as e:
            logger.warning(f"[Tracer] LangSmith 初始化失败，降级为 console: {e}")
            self._client = None

    @property
    def available(self) -> bool:
        return self._client is not None

    def start_span(self, span: TraceSpan) -> None:
        if not self.available:
            return
        try:
            from langsmith.run_helpers import RunTree

            run_type = _SPAN_TYPE_TO_RUN_TYPE.get(span.span_type, "chain")

            # 找父 RunTree
            parent_run = self._run_tree.get(span.parent_id) if span.parent_id else None

            # 构造 inputs
            inputs = {"metadata": span.metadata}
            if span.input_snapshot:
                inputs["input"] = span.input_snapshot

            kwargs: dict[str, Any] = {
                "name": span.name,
                "run_type": run_type,
                "inputs": inputs,
                "tags": [span.span_type],
            }
            if span.trace_id:
                kwargs["trace_id"] = span.trace_id
            if span.session_id:
                kwargs["session_name"] = span.session_id
            if span.metadata.get("user_id") or span.user_id:
                kwargs["metadata"] = {
                    "user_id": span.metadata.get("user_id", span.user_id),
                    "workflow_id": span.workflow_id,
                    **span.metadata,
                }

            if parent_run is not None:
                rt = parent_run.create_child(**kwargs)
            else:
                rt = RunTree(**kwargs)

            span._backend_obj = rt
            self._run_tree[span.span_id] = rt

        except Exception as e:
            logger.debug(f"[Tracer] LangSmith start_span 失败: {e}")

    def end_span(self, span: TraceSpan) -> None:
        if not self.available:
            return
        rt = getattr(span, '_backend_obj', None)
        if rt is None:
            return
        try:
            outputs = {"duration_ms": span.duration_ms}
            if span.output_snapshot:
                outputs["output"] = span.output_snapshot
            if span.metadata:
                outputs["metadata"] = span.metadata

            # 映射状态
            if span.status == "success":
                rt.end(outputs=outputs)
            else:
                rt.end(outputs={**outputs, "error_status": span.status}, error=span.status == "failed")

            # 如果是根 span，提交到 LangSmith
            if not span.parent_id:
                try:
                    rt.post()
                except Exception:
                    pass  # 异步提交失败不影响主流程
        except Exception as e:
            logger.debug(f"[Tracer] LangSmith end_span 失败: {e}")
        finally:
            # 清理内存
            self._run_tree.pop(span.span_id, None)

    def flush(self) -> None:
        """LangSmith 是异步提交的，这里触发一次 flush。"""
        if not self.available:
            return
        try:
            import langsmith
            langsmith.get_client()._queue.flush()
        except Exception:
            pass


class _LangfuseBackend(_BaseBackend):
    """Langfuse 后端（开源 LLM 可观测性平台）。

    使用 Langfuse Python SDK 的 trace/span 接口。
    """

    def __init__(self) -> None:
        self._client = None
        self._traces: dict[str, Any] = {}   # trace_id -> Langfuse Trace
        self._spans: dict[str, Any] = {}    # span_id -> Langfuse Span
        self._init_client()

    def _init_client(self) -> None:
        try:
            from langfuse import Langfuse
            # 凭证显式从配置文件读取，不依赖 LANGFUSE_* 环境变量
            from app.config import get_settings
            lf_cfg = get_settings().observability.langfuse
            if not (lf_cfg.public_key and lf_cfg.secret_key):
                logger.warning("[Tracer] Langfuse 未配置 public_key/secret_key，降级为 console")
                self._client = None
                return
            self._client = Langfuse(
                public_key=lf_cfg.public_key,
                secret_key=lf_cfg.secret_key,
                host=lf_cfg.host or "https://cloud.langfuse.com",
            )
            logger.info(f"[Tracer] Langfuse 后端初始化成功 (host={lf_cfg.host})")
        except Exception as e:
            logger.warning(f"[Tracer] Langfuse 初始化失败，降级为 console: {e}")
            self._client = None

    @property
    def available(self) -> bool:
        return self._client is not None

    def _get_or_create_trace(self, span: TraceSpan) -> Any:
        """获取或创建 Langfuse trace。"""
        if not self.available:
            return None
        trace_id = span.trace_id or "default"
        if trace_id not in self._traces:
            trace = self._client.trace(
                id=trace_id,
                name=f"trace-{trace_id[:8]}",
                session_id=span.session_id or None,
                user_id=span.user_id or span.metadata.get("user_id"),
                metadata={
                    "workflow_id": span.workflow_id,
                    **span.metadata,
                },
            )
            self._traces[trace_id] = trace
        return self._traces[trace_id]

    def start_span(self, span: TraceSpan) -> None:
        if not self.available:
            return
        try:
            trace = self._get_or_create_trace(span)
            if trace is None:
                return

            # 找父 span
            parent_span = self._spans.get(span.parent_id) if span.parent_id else None

            # 构造输入
            input_data = span.input_snapshot or None
            if not input_data and span.metadata:
                input_data = str(span.metadata)

            if parent_span is not None:
                lf_span = parent_span.span(
                    name=span.name,
                    input=input_data,
                    type=_SPAN_TYPE_TO_RUN_TYPE.get(span.span_type, "custom"),
                    metadata={
                        "span_type": span.span_type,
                        "workflow_id": span.workflow_id,
                        **span.metadata,
                    },
                )
            else:
                lf_span = trace.span(
                    name=span.name,
                    input=input_data,
                    type=_SPAN_TYPE_TO_RUN_TYPE.get(span.span_type, "custom"),
                    metadata={
                        "span_type": span.span_type,
                        "workflow_id": span.workflow_id,
                        **span.metadata,
                    },
                )

            span._backend_obj = lf_span
            self._spans[span.span_id] = lf_span

        except Exception as e:
            logger.debug(f"[Tracer] Langfuse start_span 失败: {e}")

    def end_span(self, span: TraceSpan) -> None:
        if not self.available:
            return
        lf_span = getattr(span, '_backend_obj', None)
        if lf_span is None:
            return
        try:
            output_data = span.output_snapshot or None
            if not output_data and span.metadata:
                output_data = str(span.metadata)

            # 若 span 携带 token 用量，随 span 一起上报到 Langfuse
            usage = None
            if span.metadata.get("input_tokens") is not None or span.metadata.get("output_tokens") is not None:
                usage = {
                    "input": span.metadata.get("input_tokens", 0),
                    "output": span.metadata.get("output_tokens", 0),
                    "total": span.metadata.get("total_tokens", 0),
                }

            if span.status == "success":
                lf_span.end(output=output_data, usage=usage)
            else:
                lf_span.end(
                    output=output_data,
                    usage=usage,
                    status_message=span.status,
                    level="error" if span.status == "failed" else "warning",
                )
        except Exception as e:
            logger.debug(f"[Tracer] Langfuse end_span 失败: {e}")
        finally:
            self._spans.pop(span.span_id, None)

    def flush(self) -> None:
        """强制刷新 Langfuse 队列。"""
        if not self.available:
            return
        try:
            self._client.flush()
        except Exception:
            pass


class Tracer:
    """全链路追踪器。"""

    def __init__(self, backend: str = "console") -> None:
        self.backend_name = backend
        self._backend: _BaseBackend = self._create_backend(backend)
        self._spans: list[TraceSpan] = []
        self._current_trace_id: str = ""
        self._current_workflow_id: str = ""
        self._current_session_id: str = ""
        self._current_user_id: str = ""
        self._span_stack: list[TraceSpan] = []
        self._max_history = 10000

    def _create_backend(self, backend: str) -> _BaseBackend:
        """根据名称创建后端实例。"""
        backend = backend.lower().strip()
        if backend == "noop" or backend == "none":
            return _BaseBackend()
        elif backend == "console":
            return _ConsoleBackend()
        elif backend == "langsmith":
            ls = _LangSmithBackend()
            if ls.available:
                return ls
            logger.warning("[Tracer] LangSmith 不可用，降级为 console 后端")
            return _ConsoleBackend()
        elif backend == "langfuse":
            lf = _LangfuseBackend()
            if lf.available:
                return lf
            logger.warning("[Tracer] Langfuse 不可用，降级为 console 后端")
            return _ConsoleBackend()
        elif backend == "otel":
            from .otel_backend import _OTelBackend
            otel = _OTelBackend()
            if otel.available:
                return otel
            logger.warning("[Tracer] OTel 后端不可用，降级为 console 后端")
            return _ConsoleBackend()
        else:
            logger.warning(f"[Tracer] 未知后端 '{backend}'，使用 console")
            return _ConsoleBackend()

    # ---- 上下文设置 ----

    def set_context(
        self,
        *,
        trace_id: str | None = None,
        workflow_id: str | None = None,
        session_id: str | None = None,
        user_id: str | None = None,
    ) -> None:
        """设置当前追踪上下文。"""
        if trace_id is not None:
            self._current_trace_id = trace_id
        if workflow_id is not None:
            self._current_workflow_id = workflow_id
        if session_id is not None:
            self._current_session_id = session_id
        if user_id is not None:
            self._current_user_id = user_id

    def new_trace(self) -> str:
        """开始新的 trace，返回 trace_id。"""
        self._current_trace_id = str(uuid.uuid4())
        return self._current_trace_id

    # ---- Span 管理 ----

    def start_span(
        self,
        name: str,
        *,
        span_type: str = "custom",
        metadata: dict[str, Any] | None = None,
        input_snapshot: str = "",
    ) -> TraceSpan:
        """开始一个 span。"""
        span_id = str(uuid.uuid4())
        parent_id = self._span_stack[-1].span_id if self._span_stack else ""

        span = TraceSpan(
            span_id=span_id,
            trace_id=self._current_trace_id,
            parent_id=parent_id,
            workflow_id=self._current_workflow_id,
            session_id=self._current_session_id,
            user_id=self._current_user_id,
            span_type=span_type,
            name=name,
            status="pending",
            start_time_ms=time.time() * 1000,
            input_snapshot=input_snapshot,
            metadata=metadata or {},
        )
        self._span_stack.append(span)

        # 通知后端
        try:
            self._backend.start_span(span)
        except Exception as e:
            logger.debug(f"[Tracer] backend start_span 异常: {e}")

        return span

    def end_span(
        self,
        span: TraceSpan | None = None,
        *,
        status: str = "success",
        metadata: dict[str, Any] | None = None,
        output_snapshot: str = "",
    ) -> TraceSpan:
        """结束一个 span。"""
        if span is None:
            if not self._span_stack:
                raise RuntimeError("没有活动的 span")
            span = self._span_stack.pop()
        else:
            # 如果是栈顶则弹出，否则不移除
            if self._span_stack and self._span_stack[-1].span_id == span.span_id:
                self._span_stack.pop()

        span.end_time_ms = time.time() * 1000
        span.duration_ms = round(span.end_time_ms - span.start_time_ms, 2)
        span.status = status
        if metadata:
            span.metadata.update(metadata)
        if output_snapshot:
            span.output_snapshot = output_snapshot

        # 保存历史
        self._spans.append(span)
        if len(self._spans) > self._max_history:
            self._spans = self._spans[-self._max_history:]

        # 持久化到本地 SQLite（让可观测性页面的 trace_records 表有真实数据）
        try:
            self._persist_span(span)
        except Exception as e:
            logger.debug(f"[Tracer] 持久化 span 异常: {e}")

        # 通知后端
        try:
            self._backend.end_span(span)
        except Exception as e:
            logger.debug(f"[Tracer] backend end_span 异常: {e}")

        return span

    @staticmethod
    def _persist_span(span: "TraceSpan") -> None:
        """把 span 写入 trace_records 表（失败不影响主流程）。"""
        import json as _json
        from sqlmodel import Session
        from app.state.database import get_engine
        from app.state.models import TraceRecord

        record = TraceRecord(
            trace_id=span.trace_id or "",
            workflow_id=span.workflow_id or "",
            session_id=span.session_id or "",
            user_id=span.user_id or "",
            trace_type=span.span_type or "custom",
            status=span.status or "success",
            duration_ms=float(span.duration_ms or 0),
            input_snapshot=str(span.input_snapshot or "")[:2000],
            output_snapshot=str(span.output_snapshot or "")[:2000],
            metadata_json=_json.dumps(span.metadata or {}, ensure_ascii=False, default=str)[:4000],
        )
        # 驱动要求 timezone-aware datetime
        from datetime import timezone as _tz, datetime as _dt
        record.created_at = _dt.now(_tz.utc)
        with Session(get_engine()) as session:
            session.add(record)
            session.commit()

    @contextmanager
    def span(self, name: str, *, span_type: str = "custom", **kwargs):
        """上下文管理器形式的 span。"""
        s = self.start_span(name, span_type=span_type, **kwargs)
        try:
            yield s
            self.end_span(s, status="success")
        except Exception as e:
            self.end_span(s, status="failed", metadata={"error": str(e)})
            raise

    # ---- 便捷方法 ----

    def record(self, span_type: str, name: str, **metadata) -> TraceSpan:
        """快速记录一个瞬时 span（无持续时间）。"""
        span = TraceSpan(
            span_id=str(uuid.uuid4()),
            trace_id=self._current_trace_id,
            workflow_id=self._current_workflow_id,
            session_id=self._current_session_id,
            user_id=self._current_user_id,
            span_type=span_type,
            name=name,
            status="success",
            start_time_ms=time.time() * 1000,
            duration_ms=0.0,
            metadata=metadata,
        )
        self._spans.append(span)
        return span

    def flush(self) -> None:
        """强制刷新后端（如 Langfuse/LangSmith 的异步队列）。"""
        try:
            self._backend.flush()
        except Exception:
            pass

    # ---- 查询 ----

    def get_spans(
        self,
        *,
        trace_id: str | None = None,
        span_type: str | None = None,
        limit: int = 100,
    ) -> list[TraceSpan]:
        """查询 span 历史。"""
        spans = list(reversed(self._spans))
        if trace_id:
            spans = [s for s in spans if s.trace_id == trace_id]
        if span_type:
            spans = [s for s in spans if s.span_type == span_type]
        return spans[:limit]

    def get_trace_summary(self, trace_id: str) -> dict[str, Any]:
        """获取某个 trace 的统计摘要。"""
        trace_spans = [s for s in self._spans if s.trace_id == trace_id]
        if not trace_spans:
            return {"exists": False}

        by_type: dict[str, int] = {}
        by_status: dict[str, int] = {}
        total_duration = 0.0

        for s in trace_spans:
            by_type[s.span_type] = by_type.get(s.span_type, 0) + 1
            by_status[s.status] = by_status.get(s.status, 0) + 1
            total_duration += s.duration_ms

        return {
            "exists": True,
            "total_spans": len(trace_spans),
            "by_type": by_type,
            "by_status": by_status,
            "total_duration_ms": round(total_duration, 2),
        }

    def answer(self, question: str) -> str:
        """回答关于追踪数据的问题。"""
        q = question.lower()

        if "llm" in q and ("次" in q or "多少" in q or "count" in q):
            llm_spans = [s for s in self._spans if s.span_type == "llm_call"]
            return f"共 {len(llm_spans)} 次 LLM 调用"

        if ("最慢" in q or "最长" in q or "耗时" in q) and ("阶段" in q or "步骤" in q):
            durations = [(s.name, s.duration_ms) for s in self._spans if s.duration_ms > 0]
            if not durations:
                return "无数据"
            slowest = max(durations, key=lambda x: x[1])
            return f"最慢的步骤: {slowest[0]} ({slowest[1]:.2f}ms)"

        if "安全" in q and ("事件" in q or "多少" in q):
            sec_spans = [s for s in self._spans if s.span_type == "security_event"]
            return f"共 {len(sec_spans)} 个安全事件"

        if "工具" in q and ("成功率" in q or "成功" in q):
            tool_spans = [s for s in self._spans if s.span_type == "tool_call"]
            if not tool_spans:
                return "无工具调用数据"
            success = sum(1 for s in tool_spans if s.status == "success")
            rate = success / len(tool_spans) * 100
            return f"工具调用成功率: {rate:.1f}% ({success}/{len(tool_spans)})"

        if "总时长" in q or "总耗时" in q or "total time" in q:
            if not self._spans:
                return "无数据"
            total = sum(s.duration_ms for s in self._spans)
            return f"追踪总耗时: {total:.2f}ms"

        return "抱歉，无法理解该问题"


# 全局单例
_instance: Tracer | None = None


def get_tracer() -> Tracer:
    """获取全局追踪器单例。

    读取配置中的 tracing_backend 决定使用哪个后端。
    """
    global _instance
    if _instance is None:
        from app.config import get_settings
        settings = get_settings()
        backend = settings.observability.tracing_backend
        _instance = Tracer(backend=backend)
    return _instance


def reset_tracer() -> None:
    """重置全局追踪器（测试用）。"""
    global _instance
    if _instance is not None:
        _instance.flush()
    _instance = None
