"""Metrics Collector —— 指标收集。

收集关键性能指标。"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

from app.logging_config import get_logger

logger = get_logger(__name__)


class MetricsCollector:
    """指标收集器。"""

    def __init__(self) -> None:
        self._counters: dict[str, float] = defaultdict(float)
        self._gauges: dict[str, float] = {}
        self._histograms: dict[str, list[float]] = defaultdict(list)
        self._timers: dict[str, float] = {}

    # ---- Counters ----

    def increment(self, name: str, value: float = 1.0, labels: dict[str, str] | None = None) -> None:
        """增加计数器。"""
        key = self._make_key(name, labels)
        self._counters[key] += value

    def counter_value(self, name: str, labels: dict[str, str] | None = None) -> float:
        """获取计数器值。"""
        key = self._make_key(name, labels)
        return self._counters.get(key, 0.0)

    # ---- Gauges ----

    def set_gauge(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        """设置仪表值。"""
        key = self._make_key(name, labels)
        self._gauges[key] = value

    # ---- Histograms ----

    def observe(self, name: str, value: float, labels: dict[str, str] | None = None) -> None:
        """记录直方图观测值。"""
        key = self._make_key(name, labels)
        self._histograms[key].append(value)
        # 限制历史长度
        if len(self._histograms[key]) > 1000:
            self._histograms[key] = self._histograms[key][-1000:]

    def histogram_stats(self, name: str, labels: dict[str, str] | None = None) -> dict[str, float]:
        """获取直方图统计。"""
        key = self._make_key(name, labels)
        values = self._histograms.get(key, [])
        if not values:
            return {"count": 0, "avg": 0.0, "min": 0.0, "max": 0.0, "p50": 0.0, "p95": 0.0}
        sorted_v = sorted(values)
        n = len(sorted_v)
        return {
            "count": n,
            "avg": sum(sorted_v),
            "min": sorted_v[0],
            "max": sorted_v[-1],
            "p50": sorted_v[n // 2],
            "p95": sorted_v[int(n * 0.95)] if n > 20 else sorted_v[-1],
        }

    # ---- Timers ----

    def start_timer(self, name: str, labels: dict[str, str] | None = None) -> str:
        """开始计时，返回 timer key。"""
        key = self._make_key(name, labels)
        timer_id = f"{key}:{time.time()}"
        self._timers[timer_id] = time.time()
        return timer_id

    def stop_timer(self, timer_id: str) -> float:
        """停止计时，记录到直方图。"""
        if timer_id not in self._timers:
            return 0.0
        start = self._timers.pop(timer_id)
        duration = (time.time() - start) * 1000  # ms
        # 提取 name 出 name 部分
        name = timer_id.rsplit(":", 1)[0]
        self._histograms[name].append(duration)
        return duration

    # ---- Summary ----

    def get_summary(self) -> dict[str, Any]:
        """获取所有指标摘要。"""
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {
                k: self.histogram_stats(k.split(":")[0] if ":" in k else k)
                for k in self._histograms
            },
        }

    def reset(self) -> None:
        """重置所有指标（测试用）。"""
        self._counters.clear()
        self._gauges.clear()
        self._histograms.clear()
        self._timers.clear()

    @staticmethod
    def _make_key(name: str, labels: dict[str, str] | None) -> str:
        """生成指标键。"""
        if not labels:
            return name
        label_str = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
        return f"{name}[{label_str}]"


# 全局单例
_instance: MetricsCollector | None = None


def get_metrics() -> MetricsCollector:
    """获取全局指标收集器单例。"""
    global _instance
    if _instance is None:
        _instance = MetricsCollector()
    return _instance
