"""TestCase 管理 —— Kiwi TCMS 实现。

包含：
- KiwiTestCaseManager: 程序化调用的 Manager 类
- 多个 BaseTool: 供 Agent 调用的工具
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

from .base import BaseTestCaseManager
from .kiwi_client import KiwiTCMSClient
from .models import (
    Category,
    Component,
    Product,
    TestCase,
    TestCaseStatus,
    TestPriority,
)


class KiwiTestCaseManager(BaseTestCaseManager):
    """Kiwi TCMS TestCase 管理器。"""

    def __init__(self, client: KiwiTCMSClient | None = None) -> None:
        self._client = client or KiwiTCMSClient()
        self._status_map: dict[str, int] | None = None
        self._priority_map: dict[str, int] | None = None

    def _get_status_map(self) -> dict[str, int]:
        if self._status_map is None:
            self._status_map = self._client.get_status_map()
        return self._status_map

    def _get_priority_map(self) -> dict[str, int]:
        if self._priority_map is None:
            self._priority_map = self._client.get_priority_map()
        return self._priority_map

    def _get_case_status_map(self) -> dict[str, int]:
        return self._client.get_case_status_map()

    # ---- 产品辅助 ----

    def list_products(self) -> list[Product]:
        """列出所有产品。"""
        raw = self._client.filter_products()
        return [Product(
            id=p["id"],
            name=p["name"],
            description=p.get("description", ""),
        ) for p in raw]

    def list_categories(self, product_id: int) -> list[Category]:
        """列出产品的所有分类。"""
        raw = self._client.filter_categories({"product": product_id})
        return [Category(
            id=c["id"],
            name=c["name"],
            product_id=product_id,
            description=c.get("description", ""),
        ) for c in raw]

    def list_components(self, product_id: int) -> list[Component]:
        """列出产品的所有组件。"""
        raw = self._client.filter_components({"product": product_id})
        return [Component(
            id=c["id"],
            name=c["name"],
            product_id=product_id,
        ) for c in raw]

    # ---- TestCase CRUD ----

    def create_case(
        self,
        summary: str,
        text: str = "",
        product_id: int = 0,
        category_id: int = 0,
        priority: TestPriority = TestPriority.P3,
        status: TestCaseStatus = TestCaseStatus.CONFIRMED,
        tags: list[str] | None = None,
        estimated_duration: int = 0,
        **kwargs,
    ) -> TestCase:
        """创建测试用例。"""
        case_status_map = self._get_case_status_map()
        priority_map = self._get_priority_map()

        # 统一转为小写字符串，兼容 enum 和 str 输入
        priority_str = str(priority).lower()
        status_str = str(status).lower()

        values: dict[str, Any] = {
            "summary": summary,
            "text": text or summary,
            "product": product_id,
            "category": category_id,
            "priority": priority_map.get(priority_str, priority_map.get("medium", 3)),
            "case_status": case_status_map.get(status_str, case_status_map.get("confirmed", 2)),
        }
        if estimated_duration:
            values["estimated_time"] = estimated_duration

        raw = self._client.create_testcase(values)

        # 添加标签
        if tags:
            for tag in tags:
                try:
                    self._client.add_case_tag(raw["id"], tag)
                except Exception:
                    pass

        return self._raw_to_case(raw)

    def get_case(self, case_id: int) -> TestCase | None:
        """根据 ID 获取用例。"""
        cases = self._client.filter_testcases({"id": case_id})
        if not cases:
            return None
        return self._raw_to_case(cases[0])

    def search_cases(self, query: dict[str, Any]) -> list[TestCase]:
        """搜索测试用例。"""
        raw = self._client.filter_testcases(query)
        return [self._raw_to_case(r) for r in raw]

    def update_case(self, case_id: int, **kwargs) -> TestCase:
        """更新测试用例。"""
        # 转换字段名
        values = {}
        if "summary" in kwargs:
            values["summary"] = kwargs["summary"]
        if "text" in kwargs:
            values["text"] = kwargs["text"]
        if "priority" in kwargs:
            p_map = self._get_priority_map()
            p_val = kwargs["priority"]
            if isinstance(p_val, TestPriority):
                p_val = p_val.value
            values["priority"] = p_map.get(p_val, p_map.get("medium", 3))
        if "status" in kwargs:
            s_map = self._get_case_status_map()
            s_val = kwargs["status"]
            if isinstance(s_val, TestCaseStatus):
                s_val = s_val.value
            values["case_status"] = s_map.get(s_val, s_map.get("confirmed", 2))

        raw = self._client.update_testcase(case_id, values)
        return self._raw_to_case(raw)

    def add_tag(self, case_id: int, tag: str) -> None:
        """添加标签。"""
        self._client.add_case_tag(case_id, tag)

    def add_comment(self, case_id: int, comment: str) -> None:
        """添加评论。"""
        self._client.add_case_comment(case_id, comment)

    # ---- 辅助：raw -> model ----

    def _raw_to_case(self, raw: dict[str, Any]) -> TestCase:
        return TestCase(
            id=raw.get("id", 0),
            summary=raw.get("summary", ""),
            text=raw.get("text", ""),
            status=self._map_case_status(raw.get("case_status", "")),
            priority=self._map_priority(raw.get("priority", "")),
            product_id=raw.get("product_id", raw.get("product", 0)),
            product_name=raw.get("product__name", ""),
            category_id=raw.get("category_id", raw.get("category", 0)),
            category_name=raw.get("category__name", ""),
            author_name=raw.get("author__username", ""),
            estimated_duration_minutes=raw.get("estimated_time", 0) or 0,
        )

    @staticmethod
    def _map_case_status(value: Any) -> TestCaseStatus:
        if isinstance(value, TestCaseStatus):
            return value
        if isinstance(value, str):
            v = value.lower()
            for s in TestCaseStatus:
                if s.value in v or v in s.value:
                    return s
        return TestCaseStatus.DRAFT

    @staticmethod
    def _map_priority(value: Any) -> TestPriority:
        if isinstance(value, TestPriority):
            return value
        if isinstance(value, str):
            v = value.lower()
            for p in TestPriority:
                if p.value in v or v in p.value:
                    return p
        return TestPriority.P3


# ============================================================
#  BaseTool 实现
# ============================================================

class SearchTestCasesInput(BaseModel):
    product_id: int = Field(0, description="产品 ID")
    summary_contains: str = Field("", description="摘要包含关键词")
    category_id: int = Field(0, description="分类 ID")
    tag: str = Field("", description="标签")


class SearchTestCasesOutput(BaseModel):
    cases: list[dict] = Field(description="测试用例列表")
    total: int = Field(description="总数")


class SearchTestCasesTool(BaseTool):
    """搜索测试用例工具（READ）。"""
    name = "testm_search_cases"
    description = "在测试管理系统中搜索测试用例"
    permission = ToolPermission.READ

    @property
    def input_model(self):
        return SearchTestCasesInput

    @property
    def output_model(self):
        return SearchTestCasesOutput

    def __init__(self, manager: KiwiTestCaseManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_manager()
        query: dict[str, Any] = {}
        if validated_input.product_id:
            query["product"] = validated_input.product_id
        if validated_input.summary_contains:
            query["summary__icontains"] = validated_input.summary_contains
        if validated_input.category_id:
            query["category"] = validated_input.category_id

        cases = mgr.search_cases(query)
        case_dicts = [c.model_dump() for c in cases[:50]]  # 最多返回 50 条

        return ToolResult(
            success=True,
            data=SearchTestCasesOutput(
                cases=case_dicts,
                total=len(cases),
            ),
        )


class CreateTestCaseInput(BaseModel):
    summary: str = Field(..., description="测试用例标题")
    text: str = Field("", description="测试步骤和详情")
    product_id: int = Field(0, description="产品 ID")
    category_id: int = Field(0, description="分类 ID")
    priority: str = Field("p3", description="优先级: p1-p5")
    tags: list[str] = Field(default_factory=list, description="标签列表")


class CreateTestCaseOutput(BaseModel):
    case_id: int = Field(description="用例 ID")
    summary: str = Field(description="用例标题")
    url: str = Field("", description="用例 URL")


class CreateTestCaseTool(BaseTool):
    """创建测试用例工具（WRITE）。"""
    name = "testm_create_case"
    description = "在测试管理系统中创建新的测试用例"
    permission = ToolPermission.WRITE

    @property
    def input_model(self):
        return CreateTestCaseInput

    @property
    def output_model(self):
        return CreateTestCaseOutput

    def __init__(self, manager: KiwiTestCaseManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_manager()

        priority = TestPriority.P3
        try:
            priority = TestPriority(validated_input.priority.lower())
        except ValueError:
            pass

        case = mgr.create_case(
            summary=validated_input.summary,
            text=validated_input.text,
            product_id=validated_input.product_id,
            category_id=validated_input.category_id,
            priority=priority,
            tags=validated_input.tags,
        )

        return ToolResult(
            success=True,
            data=CreateTestCaseOutput(
                case_id=case.id,
                summary=case.summary,
                url="",
            ),
        )


# 单例缓存
_manager_instance: KiwiTestCaseManager | None = None


def _default_manager() -> KiwiTestCaseManager:
    global _manager_instance
    if _manager_instance is None:
        _manager_instance = KiwiTestCaseManager()
    return _manager_instance
