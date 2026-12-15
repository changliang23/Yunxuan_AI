"""LLM 客户端封装。"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser
from langchain_openai import ChatOpenAI

from app.config import LLMConfig, get_settings
from app.logging_config import get_logger
from app.observability.tracer import get_tracer

logger = get_logger(__name__)


class LLMClient:
    """统一 LLM 客户端。

    封装 langchain 的 ChatOpenAI，支持 OpenAI 兼容接口。
    提供原始调用、流式、流式 JSON 输出等便捷方法。
    """

    def __init__(self, config: LLMConfig | None = None) -> None:
        self._config = config or get_settings().llm
        self._chat_model = None  # 懒加载

    def _get_model(self):
        """懒加载 ChatModel。"""
        if self._chat_model is None:
            self._chat_model = self._build_model(self._config)
        return self._chat_model

    @staticmethod
    def _build_model(config: LLMConfig) -> ChatOpenAI:
        kwargs: dict[str, Any] = {
            "model": config.model,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }
        if config.base_url:
            kwargs["base_url"] = config.base_url
        if config.api_key:
            kwargs["api_key"] = config.api_key
        # 配置了 Langfuse 时挂 LangChain 回调，LLM 调用原生上报 token 用量
        lf_handler = _build_langfuse_callback()
        if lf_handler is not None:
            kwargs["callbacks"] = [lf_handler]
        return ChatOpenAI(**kwargs)

    # ---- 基础调用 ----

    def invoke(self, messages: list[BaseMessage]) -> BaseMessage:
        """同步调用 LLM。"""
        tracer = get_tracer()
        with tracer.span(
            f"llm_invoke:{self._config.model}",
            span_type="llm_call",
            metadata={
                "model": self._config.model,
                "message_count": len(messages),
                "temperature": self._config.temperature,
            },
            input_snapshot=_truncate(str(messages[-1].content) if messages else "", 500),
        ) as span:
            result = self._get_model().invoke(messages)
            output_text = str(result.content) if result.content else ""
            span.metadata.update(_extract_usage(result, messages))
            tracer.end_span(
                span,
                status="success",
                output_snapshot=_truncate(output_text, 500),
            )
            return result

    async def ainvoke(self, messages: list[BaseMessage]) -> BaseMessage:
        """异步调用 LLM。"""
        tracer = get_tracer()
        span = tracer.start_span(
            f"llm_ainvoke:{self._config.model}",
            span_type="llm_call",
            metadata={
                "model": self._config.model,
                "message_count": len(messages),
                "temperature": self._config.temperature,
            },
            input_snapshot=_truncate(str(messages[-1].content) if messages else "", 500),
        )
        try:
            result = await self._get_model().ainvoke(messages)
            output_text = str(result.content) if result.content else ""
            tracer.end_span(
                span,
                status="success",
                output_snapshot=_truncate(output_text, 500),
                metadata=_extract_usage(result, messages),
            )
            return result
        except Exception as e:
            tracer.end_span(span, status="failed", metadata={"error": str(e)})
            raise

    def stream(self, messages: list[BaseMessage]) -> AsyncIterator[BaseMessage]:
        """流式调用。"""
        # 流式调用也做记录，但结束时间在迭代结束后
        return self._get_model().stream(messages)

    # ---- 便捷方法 ----

    def call(self, prompt: str, system: str = "") -> str:
        """简单的文本调用。"""
        tracer = get_tracer()
        with tracer.span(
            "llm_call:text",
            span_type="llm_call",
            metadata={
                "model": self._config.model,
                "mode": "text",
                "has_system": bool(system),
            },
            input_snapshot=_truncate(prompt, 500),
        ) as span:
            messages: list[BaseMessage] = []
            if system:
                messages.append(SystemMessage(content=system))
            messages.append(HumanMessage(content=prompt))
            resp = self.invoke(messages)
            output_text = resp.content
            tracer.end_span(
                span,
                status="success",
                output_snapshot=_truncate(str(output_text), 500),
                metadata=_extract_usage(resp, messages),
            )
            return output_text

    async def acall(self, prompt: str, system: str = "") -> str:
        """异步简单的文本调用。"""
        tracer = get_tracer()
        span = tracer.start_span(
            "llm_acall:text",
            span_type="llm_call",
            metadata={
                "model": self._config.model,
                "mode": "text",
                "has_system": bool(system),
            },
            input_snapshot=_truncate(prompt, 500),
        )
        try:
            messages: list[BaseMessage] = []
            if system:
                messages.append(SystemMessage(content=system))
            messages.append(HumanMessage(content=prompt))
            resp = await self.ainvoke(messages)
            output_text = resp.content
            tracer.end_span(
                span,
                status="success",
                output_snapshot=_truncate(str(output_text), 500),
                metadata=_extract_usage(resp, messages),
            )
            return output_text
        except Exception as e:
            tracer.end_span(span, status="failed", metadata={"error": str(e)})
            raise

    def call_json(self, prompt: str, system: str = "") -> dict[str, Any]:
        """调用并解析 JSON 输出。"""
        tracer = get_tracer()
        with tracer.span(
            "llm_call:json",
            span_type="llm_call",
            metadata={
                "model": self._config.model,
                "mode": "json",
            },
            input_snapshot=_truncate(prompt, 500),
        ) as span:
            messages: list[BaseMessage] = []
            if system:
                messages.append(SystemMessage(content=system))
            messages.append(HumanMessage(content=prompt))
            chain = self._get_model() | JsonOutputParser()
            result = chain.invoke(messages)
            tracer.end_span(
                span,
                status="success",
                metadata={
                    "output_keys": list(result.keys()) if isinstance(result, dict) else [],
                },
                output_snapshot=_truncate(str(result), 500),
            )
            return result

    async def acall_json(self, prompt: str, system: str = "") -> dict[str, Any]:
        """异步调用并解析 JSON 输出。"""
        tracer = get_tracer()
        span = tracer.start_span(
            "llm_acall:json",
            span_type="llm_call",
            metadata={
                "model": self._config.model,
                "mode": "json",
            },
            input_snapshot=_truncate(prompt, 500),
        )
        try:
            messages: list[BaseMessage] = []
            if system:
                messages.append(SystemMessage(content=system))
            messages.append(HumanMessage(content=prompt))
            chain = self._get_model() | JsonOutputParser()
            result = await chain.ainvoke(messages)
            tracer.end_span(
                span,
                status="success",
                metadata={
                    "output_keys": list(result.keys()) if isinstance(result, dict) else [],
                },
                output_snapshot=_truncate(str(result), 500),
            )
            return result
        except Exception as e:
            tracer.end_span(span, status="failed", metadata={"error": str(e)})
            raise

    @property
    def model(self) -> ChatOpenAI:
        """获取底层 ChatModel（供 LangGraph 使用）。"""
        return self._get_model()


def _truncate(text: str, max_len: int) -> str:
    """截断文本，用于埋点快照（避免存太多数据）。"""
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len] + f"...[truncated, total {len(text)} chars]"


def _estimate_tokens(text: str) -> int:
    """粗略估算 token 数（约等于中文字数 + 英文单词数的 1.3 倍）。

    不依赖 tiktoken，避免额外依赖。实际生产可替换为精确计数。
    """
    if not text:
        return 0
    # 简单估算：中文按 1 char = 1 token，英文按 1 word = 0.75 token
    chinese_chars = sum(1 for c in text if '一' <= c <= '鿿')
    english_words = len([w for w in text.split() if w and w[0].isascii()])
    return max(1, int(chinese_chars + english_words * 0.75))


def _extract_usage(result: BaseMessage, messages: list[BaseMessage]) -> dict[str, int]:
    """从 LLM 响应中提取权威 token 用量。

    优先取 LangChain 标准的 usage_metadata（input/output/total tokens），
    兼容网关放在 response_metadata["token_usage"] 的情况；
    两者都缺失时降级为启发式估算。
    """
    usage = getattr(result, "usage_metadata", None) or {}
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")

    if input_tokens is None or output_tokens is None:
        token_usage = (getattr(result, "response_metadata", {}) or {}).get("token_usage") or {}
        input_tokens = input_tokens if input_tokens is not None else token_usage.get("prompt_tokens")
        output_tokens = output_tokens if output_tokens is not None else token_usage.get("completion_tokens")

    # 降级：API 未返回 usage 时用估算兜底
    if not input_tokens:
        input_tokens = _estimate_tokens(" ".join(str(m.content) for m in messages))
    if not output_tokens:
        output_tokens = _estimate_tokens(str(result.content) if result.content else "")

    total = usage.get("total_tokens") or int(input_tokens) + int(output_tokens)
    return {
        "input_tokens": int(input_tokens),
        "output_tokens": int(output_tokens),
        "total_tokens": int(total),
    }


_LANGFUSE_CLIENT = None  # 模块级单例，避免重复创建 & 保证退出时 flush


def _build_langfuse_callback():
    """若 config.yaml 配置了 Langfuse，返回 LangChain 回调处理器。

    LLM 调用会因此自动出现在 Langfuse 平台，并携带精确 token 用量与成本。
    任何失败都静默降级（返回 None），不影响主流程。
    """
    global _LANGFUSE_CLIENT
    try:
        from app.config import get_settings
        lf_cfg = get_settings().observability.langfuse
        if not lf_cfg.enabled or not (lf_cfg.public_key and lf_cfg.secret_key):
            return None
        from langfuse import Langfuse
        from langfuse.langchain import CallbackHandler

        # v5: 先按 key 注册全局客户端，再用同 key 取回调处理器；单例 + 退出 flush
        if _LANGFUSE_CLIENT is None:
            _LANGFUSE_CLIENT = Langfuse(
                public_key=lf_cfg.public_key,
                secret_key=lf_cfg.secret_key,
                host=lf_cfg.host or "https://cloud.langfuse.com",
            )
            import atexit
            atexit.register(_safe_flush_langfuse)
        return CallbackHandler(public_key=lf_cfg.public_key)
    except Exception as e:
        logger.debug(f"[LLMClient] Langfuse 回调构建失败，跳过: {e}")
        return None


def _safe_flush_langfuse() -> None:
    """进程退出时把 Langfuse 批次数据 flush 出去（否则云端看不到）。"""
    global _LANGFUSE_CLIENT
    if _LANGFUSE_CLIENT is None:
        return
    try:
        _LANGFUSE_CLIENT.flush()
        logger.info("[Langfuse] 已 flush 待发送数据")
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[Langfuse] flush 失败: {e}")


# 全局单例
_instance: LLMClient | None = None


def get_llm_client() -> LLMClient:
    """获取全局 LLM 客户端单例。"""
    global _instance
    if _instance is None:
        _instance = LLMClient()
    return _instance
