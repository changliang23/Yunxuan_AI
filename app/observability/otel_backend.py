"""OpenTelemetry 追踪后端实现。

将 TraceSpan 转换为 OTel Spans，支持导出到：
- OTLP Collector (gRPC / HTTP)
- Jaeger
- Zipkin
- Prometheus (metrics)

特点：
- 可选依赖：没有安装 opentelemetry 包时自动降级
- 支持标准 OTLP 协议，兼容几乎所有可观测性平台
- 自动携带 4 ID 系统（trace_id / workflow_id / session_id / user_id）作为属性
- 支持 Metrics 同步导出（Counter / Gauge / Histogram）
"""

from __future__ import annotations

import os
from typing import Any

from app.logging_config import get_logger

from .tracer import TraceSpan, _BaseBackend

logger = get_logger(__name__)

# span_type → OTel span name 前缀映射
_SPAN_TYPE_PREFIX: dict[str, str] = {
    "llm_call": "llm.",
    "tool_call": "tool.",
    "tool_result": "tool_result.",
    "agent_step": "agent.",
    "rag_query": "rag.",
    "approval": "approval.",
    "security_event": "security.",
    "stage_transition": "stage.",
    "checkpoint": "checkpoint.",
    "evaluation": "eval.",
    "error": "error.",
    "custom": "custom.",
}


class _OTelBackend(_BaseBackend):
    """OpenTelemetry 后端。

    支持的环境变量配置：
    - OTEL_EXPORTER_OTLP_ENDPOINT: OTLP Collector 地址
    - OTEL_EXPORTER_OTLP_PROTOCOL: grpc / http/protobuf
    - OTEL_SERVICE_NAME: 服务名（默认 yunxuan-ai-platform）
    - OTEL_TRACES_SAMPLER: 采样器（默认 parentbased_always_on）
    """

    def __init__(self) -> None:
        self._tracer = None
        self._meter = None
        self._provider = None
        self._span_map: dict[str, Any] = {}  # span_id -> OTel Span
        self._context_map: dict[str, Any] = {}  # span_id -> Context token
        self._available = False
        self._init_otel()

    @property
    def available(self) -> bool:
        return self._available

    def _init_otel(self) -> None:
        """初始化 OpenTelemetry。"""
        try:
            from opentelemetry import trace, metrics
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import (
                BatchSpanProcessor,
                ConsoleSpanExporter,
            )
            from opentelemetry.sdk.metrics import MeterProvider
            from opentelemetry.sdk.metrics.export import (
                PeriodicExportingMetricReader,
                ConsoleMetricExporter,
            )
            from opentelemetry.sdk.resources import Resource

            # 服务资源标识
            service_name = os.environ.get("OTEL_SERVICE_NAME", "yunxuan-ai-platform")
            resource = Resource.create({
                "service.name": service_name,
                "service.version": "1.0.0",
            })

            # Trace Provider
            self._provider = TracerProvider(resource=resource)
            trace.set_tracer_provider(self._provider)

            # 配置导出器
            self._setup_span_exporter(self._provider)

            self._tracer = trace.get_tracer("yunxuan.ai.agent")

            # Metrics Provider
            meter_provider = MeterProvider(resource=resource)
            metrics.set_meter_provider(meter_provider)
            self._setup_metric_exporter(meter_provider)
            self._meter = metrics.get_meter("yunxuan.ai.agent")

            self._available = True
            logger.info("[Tracer] OpenTelemetry 后端初始化成功")

        except ImportError as e:
            logger.warning(
                f"[Tracer] OpenTelemetry 包未安装 ({e})，"
                "请运行 pip install opentelemetry-api opentelemetry-sdk "
                "opentelemetry-exporter-otlp，当前降级为 console"
            )
            self._available = False
        except Exception as e:
            logger.warning(f"[Tracer] OpenTelemetry 初始化失败，降级为 console: {e}")
            self._available = False

    def _setup_span_exporter(self, provider: Any) -> None:
        """配置 Span 导出器。

        优先级：
        1. OTLP gRPC 导出器（如果配置了 OTEL_EXPORTER_OTLP_ENDPOINT）
        2. OTLP HTTP 导出器
        3. 控制台导出器（本地调试用）
        """
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
        otlp_protocol = os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc")

        if otlp_endpoint:
            try:
                if otlp_protocol == "grpc":
                    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                        OTLPSpanExporter,
                    )
                    exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
                else:
                    from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                        OTLPSpanExporter,
                    )
                    exporter = OTLPSpanExporter(endpoint=f"{otlp_endpoint}/v1/traces")

                provider.add_span_processor(BatchSpanProcessor(exporter))
                logger.info(
                    f"[Tracer] OTLP Span 导出器已配置: {otlp_endpoint} ({otlp_protocol})"
                )
                return
            except ImportError as e:
                logger.warning(
                    f"[Tracer] OTLP 导出器不可用 ({e})，降级为控制台导出"
                )

        # 默认控制台导出（开发用）
        provider.add_span_processor(
            BatchSpanProcessor(ConsoleSpanExporter())
        )
        logger.info("[Tracer] 使用控制台 Span 导出器（开发模式）")

    def _setup_metric_exporter(self, meter_provider: Any) -> None:
        """配置 Metrics 导出器。"""
        from opentelemetry.sdk.metrics.export import (
            PeriodicExportingMetricReader,
            ConsoleMetricExporter,
        )

        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")

        if otlp_endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import (
                    OTLPMetricExporter,
                )
                exporter = OTLPMetricExporter(endpoint=otlp_endpoint)
                reader = PeriodicExportingMetricReader(exporter, export_interval_millis=5000)
                meter_provider.add_metric_reader(reader)
                logger.info("[Tracer] OTLP Metric 导出器已配置")
                return
            except ImportError:
                pass

        # 控制台指标导出
        reader = PeriodicExportingMetricReader(
            ConsoleMetricExporter(),
            export_interval_millis=30000,  # 30 秒一次，减少噪音
        )
        meter_provider.add_metric_reader(reader)

    # ---- Span 操作 ----

    def start_span(self, span: TraceSpan) -> None:
        if not self._available or self._tracer is None:
            return

        try:
            from opentelemetry import trace as otel_trace
            from opentelemetry.trace import StatusCode, SpanKind

            # 构造 span 名称
            prefix = _SPAN_TYPE_PREFIX.get(span.span_type, "custom.")
            span_name = f"{prefix}{span.name or span.span_type}"

            # 找父 span context
            context = None
            if span.parent_id and span.parent_id in self._context_map:
                context = self._context_map[span.parent_id]

            # 构造属性（携带 4 ID + metadata）
            attributes = self._build_attributes(span)

            # 选择 span kind
            kind = self._map_span_kind(span.span_type)

            # 创建 span
            if context:
                otel_span = self._tracer.start_span(
                    span_name,
                    context=context,
                    attributes=attributes,
                    kind=kind,
                    start_time=span.start_time_ms * 1e6
                    if span.start_time_ms > 0 else None,
                )
            else:
                otel_span = self._tracer.start_span(
                    span_name,
                    attributes=attributes,
                    kind=kind,
                    start_time=span.start_time_ms * 1e6
                    if span.start_time_ms > 0 else None,
                )

            # 激活 context（供子 span 使用）
            token = otel_trace.set_span_in_context(otel_span)

            self._span_map[span.span_id] = otel_span
            self._context_map[span.span_id] = token
            span._backend_obj = otel_span

        except Exception as e:
            logger.debug(f"[Tracer] OTel start_span 失败: {e}")

    def end_span(self, span: TraceSpan) -> None:
        if not self._available:
            return

        otel_span = self._span_map.get(span.span_id)
        if otel_span is None:
            return

        try:
            from opentelemetry.trace import StatusCode

            # 设置状态
            if span.status == "success":
                otel_span.set_status(StatusCode.OK)
            elif span.status == "failed":
                otel_span.set_status(StatusCode.ERROR, span.name)
            # blocked / pending 保持默认 UNSET

            # 添加事件（输出快照）
            if span.output_snapshot:
                otel_span.add_event(
                    "output",
                    {"snapshot": span.output_snapshot[:4096]},  # 限制大小
                )

            # 记录持续时间属性
            otel_span.set_attribute("duration_ms", span.duration_ms)

            # 如果有错误，记录异常
            if span.status == "failed" and span.output_snapshot:
                otel_span.record_exception(Exception(span.output_snapshot[:1000]))

            # 结束 span
            otel_span.end(
                end_time=span.end_time_ms * 1e6 if span.end_time_ms > 0 else None
            )

        except Exception as e:
            logger.debug(f"[Tracer] OTel end_span 失败: {e}")
        finally:
            self._span_map.pop(span.span_id, None)
            self._context_map.pop(span.span_id, None)

    def flush(self) -> None:
        """强制刷新导出器。"""
        if not self._available or self._provider is None:
            return
        try:
            self._provider.force_flush()
        except Exception:
            pass

    # ---- Metrics 支持 ----

    def record_counter(self, name: str, value: int = 1, attributes: dict[str, Any] | None = None) -> None:
        """记录计数器指标。"""
        if not self._available or self._meter is None:
            return
        try:
            counter = self._meter.create_counter(
                name=name,
                description=f"Counter: {name}",
            )
            counter.add(value, attributes or {})
        except Exception as e:
            logger.debug(f"[Tracer] OTel counter 记录失败: {e}")

    def record_gauge(self, name: str, value: float, attributes: dict[str, Any] | None = None) -> None:
        """记录仪表盘指标（通过 Callback 方式）。"""
        if not self._available or self._meter is None:
            return
        try:
            # OTel Gauge 通过 observable gauge 实现
            # 这里用 updown_counter 近似（简化实现）
            gauge = self._meter.create_up_down_counter(
                name=name,
                description=f"Gauge: {name}",
            )
            gauge.add(value, attributes or {})
        except Exception as e:
            logger.debug(f"[Tracer] OTel gauge 记录失败: {e}")

    def record_histogram(self, name: str, value: float, attributes: dict[str, Any] | None = None) -> None:
        """记录直方图指标。"""
        if not self._available or self._meter is None:
            return
        try:
            histogram = self._meter.create_histogram(
                name=name,
                description=f"Histogram: {name}",
                unit="ms",
            )
            histogram.record(value, attributes or {})
        except Exception as e:
            logger.debug(f"[Tracer] OTel histogram 记录失败: {e}")

    # ---- 辅助方法 ----

    @staticmethod
    def _build_attributes(span: TraceSpan) -> dict[str, Any]:
        """从 TraceSpan 构建 OTel 属性字典。"""
        attrs: dict[str, Any] = {
            "span.type": span.span_type,
            "span.status": span.status,
        }

        # 4 ID 系统
        if span.trace_id:
            attrs["trace.id"] = span.trace_id
        if span.workflow_id:
            attrs["workflow.id"] = span.workflow_id
        if span.session_id:
            attrs["session.id"] = span.session_id
        if span.user_id:
            attrs["user.id"] = span.user_id

        # Metadata（扁平化处理）
        for key, value in (span.metadata or {}).items():
            if isinstance(value, (str, int, float, bool)):
                attrs[f"meta.{key}"] = value
            else:
                attrs[f"meta.{key}"] = str(value)[:256]

        # 输入快照（截断）
        if span.input_snapshot:
            attrs["input.preview"] = span.input_snapshot[:256]

        return attrs

    @staticmethod
    def _map_span_kind(span_type: str):
        """映射 span 类型到 OTel SpanKind。"""
        from opentelemetry.trace import SpanKind

        kind_map = {
            "llm_call": SpanKind.CLIENT,
            "tool_call": SpanKind.CLIENT,
            "rag_query": SpanKind.CLIENT,
            "agent_step": SpanKind.INTERNAL,
            "stage_transition": SpanKind.INTERNAL,
            "checkpoint": SpanKind.INTERNAL,
            "evaluation": SpanKind.INTERNAL,
            "approval": SpanKind.INTERNAL,
            "security_event": SpanKind.INTERNAL,
            "error": SpanKind.INTERNAL,
            "custom": SpanKind.INTERNAL,
        }
        return kind_map.get(span_type, SpanKind.INTERNAL)
