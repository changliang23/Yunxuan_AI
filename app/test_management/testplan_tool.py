"""TestPlan 管理 —— Kiwi TCMS 实现。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.tools.base import BaseTool, ToolContext, ToolPermission, ToolResult

from .base import BaseTestPlanManager
from .kiwi_client import KiwiTCMSClient
from .models import TestCase, TestPlan
from .testcase_tool import KiwiTestCaseManager


class KiwiTestPlanManager(BaseTestPlanManager):
    """Kiwi TCMS TestPlan 管理器。"""

    def __init__(
        self,
        client: KiwiTCMSClient | None = None,
        case_manager: KiwiTestCaseManager | None = None,
    ) -> None:
        self._client = client or KiwiTCMSClient()
        self._case_manager = case_manager or KiwiTestCaseManager(self._client)

    # ---- CRUD ----

    def create_plan(
        self,
        name: str,
        product_id: int,
        product_version_id: int = 0,
        description: str = "",
        plan_type: str = "",
        type_id: int = 0,
        **kwargs,
    ) -> TestPlan:
        """创建测试计划。"""
        # 兼容 version_id / version 等别名
        version_id = (
            product_version_id
            or kwargs.get("version_id", 0)
            or kwargs.get("version", 0)
        )

        # 解析 plan_type：优先用 type_id，其次用 plan_type 名称解析，最后默认 1
        if type_id:
            resolved_type_id = type_id
        elif plan_type:
            resolved_type_id = self._get_plan_type_id(plan_type)
        else:
            resolved_type_id = 1  # 默认 Unit

        values: dict[str, Any] = {
            "name": name,
            "product": product_id,
            "product_version": version_id,
            "type": resolved_type_id,
            "text": description,
        }

        raw = self._client.create_testplan(values)
        return self._raw_to_plan(raw)

    def get_plan(self, plan_id: int) -> TestPlan | None:
        """根据 ID 获取计划。"""
        plans = self._client.filter_testplans({"id": plan_id})
        if not plans:
            return None
        return self._raw_to_plan(plans[0])

    def search_plans(self, query: dict[str, Any]) -> list[TestPlan]:
        """搜索测试计划。"""
        raw = self._client.filter_testplans(query)
        return [self._raw_to_plan(r) for r in raw]

    def update_plan(self, plan_id: int, **kwargs) -> TestPlan:
        """更新测试计划。"""
        values: dict[str, Any] = {}
        if "name" in kwargs:
            values["name"] = kwargs["name"]
        if "description" in kwargs:
            values["text"] = kwargs["description"]

        raw = self._client.update_testplan(plan_id, values)
        return self._raw_to_plan(raw)

    # ---- 用例关联 ----

    def add_case(self, plan_id: int, case_id: int) -> None:
        """向计划添加用例。"""
        self._client.add_plan_case(plan_id, case_id)

    def remove_case(self, plan_id: int, case_id: int) -> None:
        """从计划移除用例。"""
        self._client.remove_plan_case(plan_id, case_id)

    def add_cases(self, plan_id: int, case_ids: list[int]) -> int:
        """批量添加用例，返回成功数量。"""
        count = 0
        for cid in case_ids:
            try:
                self.add_case(plan_id, cid)
                count += 1
            except Exception:
                pass
        return count

    def list_cases(self, plan_id: int) -> list[TestCase]:
        """列出计划中的所有用例。"""
        # Kiwi 的 TestPlan 没有直接 list_case 方法，通过 TestCase filter 查询
        raw = self._client.filter_testcases({"plan": plan_id})
        return [self._case_manager._raw_to_case(r) for r in raw]

    # ---- 辅助 ----

    def _raw_to_plan(self, raw: dict[str, Any]) -> TestPlan:
        type_val = raw.get("type__name", raw.get("type", ""))
        # 如果 type 是数字 ID，尝试解析为名称
        if isinstance(type_val, int) or (isinstance(type_val, str) and type_val.isdigit()):
            type_val = self._get_plan_type_name(int(type_val))
        return TestPlan(
            id=raw.get("id", 0),
            name=raw.get("name", ""),
            description=raw.get("text", ""),
            type=str(type_val),
            product_id=raw.get("product_id", raw.get("product", 0)),
            product_name=raw.get("product__name", ""),
            product_version_id=raw.get("product_version_id", raw.get("product_version", 0)),
            product_version_name=raw.get("product_version__value", ""),
            author_name=raw.get("author__username", ""),
            case_count=raw.get("num_cases", 0) or 0,
        )

    _plan_type_id_cache: dict[str, int] | None = None
    _plan_type_cache: dict[int, str] | None = None

    def _get_plan_type_id(self, name: str) -> int:
        """根据名称获取计划类型 ID。"""
        if self._plan_type_id_cache is None:
            self._plan_type_id_cache = {}
            try:
                types = self._client.call("PlanType.filter", {})
                for t in types:
                    self._plan_type_id_cache[t["name"].lower()] = t["id"]
            except Exception:
                pass
        return self._plan_type_id_cache.get(name.lower(), 1)

    def _get_plan_type_name(self, type_id: int) -> str:
        """根据 ID 获取计划类型名称。"""
        if self._plan_type_cache is None:
            self._plan_type_cache = {}
            try:
                types = self._client.call("PlanType.filter", {})
                for t in types:
                    self._plan_type_cache[t["id"]] = t["name"]
            except Exception:
                pass
        return self._plan_type_cache.get(type_id, str(type_id))


# ============================================================
#  BaseTool 实现
# ============================================================

class CreateTestPlanInput(BaseModel):
    name: str = Field(..., description="测试计划名称")
    description: str = Field("", description="计划描述")
    product_id: int = Field(0, description="产品 ID")
    version_id: int = Field(0, description="产品版本 ID")
    plan_type: str = Field("Regression", description="计划类型")


class CreateTestPlanOutput(BaseModel):
    plan_id: int = Field(description="计划 ID")
    name: str = Field(description="计划名称")
    url: str = Field("", description="计划 URL")


class CreateTestPlanTool(BaseTool):
    """创建测试计划工具（WRITE）。"""
    name = "testm_create_plan"
    description = "在测试管理系统中创建新的测试计划"
    permission = ToolPermission.WRITE

    @property
    def input_model(self):
        return CreateTestPlanInput

    @property
    def output_model(self):
        return CreateTestPlanOutput

    def __init__(self, manager: KiwiTestPlanManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_plan_manager()

        plan = mgr.create_plan(
            name=validated_input.name,
            description=validated_input.description,
            product_id=validated_input.product_id,
            product_version_id=validated_input.version_id,
            plan_type=validated_input.plan_type,
        )

        return ToolResult(
            success=True,
            data=CreateTestPlanOutput(
                plan_id=plan.id,
                name=plan.name,
                url="",
            ),
        )


class AddCaseToPlanInput(BaseModel):
    plan_id: int = Field(..., description="测试计划 ID")
    case_ids: list[int] = Field(description="要添加的用例 ID 列表")


class AddCaseToPlanOutput(BaseModel):
    plan_id: int = Field(description="计划 ID")
    added_count: int = Field(description="成功添加的用例数")
    total_cases: int = Field(description="计划中用例总数")


class AddCaseToPlanTool(BaseTool):
    """向测试计划添加用例（WRITE）。"""
    name = "testm_add_cases_to_plan"
    description = "向测试计划添加一个或多个测试用例"
    permission = ToolPermission.WRITE

    @property
    def input_model(self):
        return AddCaseToPlanInput

    @property
    def output_model(self):
        return AddCaseToPlanOutput

    def __init__(self, manager: KiwiTestPlanManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_plan_manager()

        added = mgr.add_cases(validated_input.plan_id, validated_input.case_ids)
        cases = mgr.list_cases(validated_input.plan_id)

        return ToolResult(
            success=True,
            data=AddCaseToPlanOutput(
                plan_id=validated_input.plan_id,
                added_count=added,
                total_cases=len(cases),
            ),
        )


class ListPlanCasesInput(BaseModel):
    plan_id: int = Field(..., description="测试计划 ID")


class ListPlanCasesOutput(BaseModel):
    plan_id: int = Field(description="计划 ID")
    cases: list[dict] = Field(description="用例列表")
    total: int = Field(description="用例总数")


class ListPlanCasesTool(BaseTool):
    """列出计划中的用例（READ）。"""
    name = "testm_list_plan_cases"
    description = "列出指定测试计划中的所有测试用例"
    permission = ToolPermission.READ

    @property
    def input_model(self):
        return ListPlanCasesInput

    @property
    def output_model(self):
        return ListPlanCasesOutput

    def __init__(self, manager: KiwiTestPlanManager | None = None) -> None:
        super().__init__()
        self._manager = manager

    def execute(self, validated_input: BaseModel, context: ToolContext) -> ToolResult:
        mgr = self._manager or _default_plan_manager()
        cases = mgr.list_cases(validated_input.plan_id)
        case_dicts = [c.model_dump() for c in cases]

        return ToolResult(
            success=True,
            data=ListPlanCasesOutput(
                plan_id=validated_input.plan_id,
                cases=case_dicts,
                total=len(cases),
            ),
        )


# 单例缓存
_plan_manager_instance: KiwiTestPlanManager | None = None


def _default_plan_manager() -> KiwiTestPlanManager:
    global _plan_manager_instance
    if _plan_manager_instance is None:
        _plan_manager_instance = KiwiTestPlanManager()
    return _plan_manager_instance
