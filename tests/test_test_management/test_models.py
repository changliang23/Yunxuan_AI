"""测试数据模型。"""

from app.test_management.models import (
    Bug,
    BugStatus,
    ExecutionStatus,
    TestCase,
    TestCaseStatus,
    TestExecution,
    TestPlan,
    TestPriority,
    TestRun,
)


class TestEnums:
    def test_test_case_status_values(self):
        assert TestCaseStatus.DRAFT.value == "draft"
        assert TestCaseStatus.REVIEW.value == "review"
        assert TestCaseStatus.CONFIRMED.value == "confirmed"
        assert TestCaseStatus.REJECTED.value == "rejected"

    def test_execution_status_values(self):
        assert ExecutionStatus.IDLE.value == "idle"
        assert ExecutionStatus.PASSED.value == "passed"
        assert ExecutionStatus.FAILED.value == "failed"
        assert ExecutionStatus.BLOCKED.value == "blocked"
        assert ExecutionStatus.SKIPPED.value == "skipped"
        assert ExecutionStatus.ERROR.value == "error"

    def test_bug_status_values(self):
        assert BugStatus.OPEN.value == "open"
        assert BugStatus.IN_PROGRESS.value == "in_progress"
        assert BugStatus.RESOLVED.value == "resolved"
        assert BugStatus.CLOSED.value == "closed"
        assert BugStatus.REOPENED.value == "reopened"

    def test_priority_values(self):
        assert TestPriority.P1.value == "p1"
        assert TestPriority.P3.value == "p3"
        assert TestPriority.P5.value == "p5"


class TestModels:
    def test_test_case_defaults(self):
        case = TestCase(id=1, summary="Test case", text="Steps")
        assert case.id == 1
        assert case.summary == "Test case"
        assert case.status == TestCaseStatus.DRAFT
        assert case.priority == TestPriority.P3

    def test_test_plan_defaults(self):
        plan = TestPlan(id=1, name="Test Plan")
        assert plan.id == 1
        assert plan.name == "Test Plan"
        assert plan.case_count == 0

    def test_test_run_defaults(self):
        run = TestRun(id=1, summary="Run 1")
        assert run.id == 1
        assert run.total_cases == 0

    def test_test_execution_defaults(self):
        exec_item = TestExecution(id=1, case_id=1, run_id=1)
        assert exec_item.id == 1
        assert exec_item.status == ExecutionStatus.IDLE
        assert exec_item.duration_seconds == 0.0

    def test_bug_defaults(self):
        bug = Bug(summary="Bug title")
        assert bug.summary == "Bug title"
        assert bug.status == BugStatus.OPEN
