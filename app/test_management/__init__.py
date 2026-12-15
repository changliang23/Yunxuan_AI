"""测试管理模块 —— 集成 Kiwi TCMS 等测试管理工具。

可插拔设计：通过 test_management.provider 配置切换后端。
默认提供 Kiwi TCMS 实现。
"""

from .models import (
    TestCase,
    TestPlan,
    TestRun,
    TestExecution,
    Bug,
    TestCaseStatus,
    ExecutionStatus,
    BugStatus,
    TestPriority,
)
from .manager import TestManager, get_test_manager

__all__ = [
    "TestCase",
    "TestPlan",
    "TestRun",
    "TestExecution",
    "Bug",
    "TestCaseStatus",
    "ExecutionStatus",
    "BugStatus",
    "TestPriority",
    "TestManager",
    "get_test_manager",
]
