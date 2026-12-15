"""测试 pytest 结果导入功能。"""

from app.test_management.models import ExecutionStatus
from app.test_management.testrun_tool import _pytest_outcome_to_status


class TestPytestOutcomeMapping:
    def test_passed(self):
        assert _pytest_outcome_to_status("passed") == ExecutionStatus.PASSED

    def test_failed(self):
        assert _pytest_outcome_to_status("failed") == ExecutionStatus.FAILED

    def test_skipped(self):
        assert _pytest_outcome_to_status("skipped") == ExecutionStatus.SKIPPED

    def test_error(self):
        assert _pytest_outcome_to_status("error") == ExecutionStatus.ERROR

    def test_xfailed(self):
        assert _pytest_outcome_to_status("xfailed") == ExecutionStatus.FAILED

    def test_xpassed(self):
        assert _pytest_outcome_to_status("xpassed") == ExecutionStatus.PASSED

    def test_case_insensitive(self):
        assert _pytest_outcome_to_status("PASSED") == ExecutionStatus.PASSED
        assert _pytest_outcome_to_status("Failed") == ExecutionStatus.FAILED

    def test_unknown_defaults_to_blocked(self):
        assert _pytest_outcome_to_status("unknown_status") == ExecutionStatus.BLOCKED
