"""测试 Bug 集成。"""

import pytest

from app.test_management.bug_integration import BugIntegration, _jira_status_to_bug_status
from app.test_management.models import BugStatus, ExecutionStatus, TestExecution


class TestJiraStatusMapping:
    def test_open_statuses(self):
        assert _jira_status_to_bug_status("Open") == BugStatus.OPEN
        assert _jira_status_to_bug_status("To Do") == BugStatus.OPEN
        assert _jira_status_to_bug_status("新建") == BugStatus.OPEN
        assert _jira_status_to_bug_status("待办") == BugStatus.OPEN

    def test_in_progress_statuses(self):
        assert _jira_status_to_bug_status("In Progress") == BugStatus.IN_PROGRESS
        assert _jira_status_to_bug_status("进行中") == BugStatus.IN_PROGRESS

    def test_closed_statuses(self):
        assert _jira_status_to_bug_status("Closed") == BugStatus.CLOSED
        assert _jira_status_to_bug_status("Done") == BugStatus.CLOSED
        assert _jira_status_to_bug_status("Resolved") == BugStatus.CLOSED
        assert _jira_status_to_bug_status("已关闭") == BugStatus.CLOSED
        assert _jira_status_to_bug_status("已解决") == BugStatus.CLOSED

    def test_reopened_status(self):
        assert _jira_status_to_bug_status("Reopened") == BugStatus.REOPENED

    def test_unknown_defaults_to_open(self):
        assert _jira_status_to_bug_status("WeirdStatus") == BugStatus.OPEN

    def test_case_insensitive(self):
        assert _jira_status_to_bug_status("OPEN") == BugStatus.OPEN
        assert _jira_status_to_bug_status("done") == BugStatus.CLOSED


class TestBugIntegration:
    def test_auto_create_disabled_returns_open_bug(self):
        """auto_create_bugs=False 时不创建 Jira Bug，直接返回内存 Bug。"""
        integration = BugIntegration(auto_create_bugs=False)
        exec_item = TestExecution(
            id=1, case_id=10, run_id=5, case_summary="test_login",
            status=ExecutionStatus.FAILED,
        )

        bug = integration.create_bug_from_failed_execution(exec_item)

        assert bug.summary == "test_login"
        assert bug.status == BugStatus.OPEN
        assert bug.external_id == ""  # 没有 Jira ID

    def test_no_jira_client_returns_open_bug(self):
        """没有 Jira 客户端时不创建。"""
        integration = BugIntegration(jira_client=None, auto_create_bugs=True)
        exec_item = TestExecution(
            id=1, case_id=10, run_id=5, case_summary="test_login",
            status=ExecutionStatus.FAILED,
        )

        bug = integration.create_bug_from_failed_execution(exec_item)

        assert bug.status == BugStatus.OPEN
        assert bug.external_id == ""

    def test_resolve_bug_on_pass_not_passed_returns_false(self):
        """状态不是 PASSED 时不处理。"""
        integration = BugIntegration(auto_resolve_on_pass=True)
        exec_item = TestExecution(
            id=1, case_id=10, run_id=5, case_summary="test_login",
            status=ExecutionStatus.FAILED,
        )

        result = integration.resolve_bug_on_pass(exec_item)
        assert result is False

    def test_resolve_bug_no_bug_linked_returns_false(self):
        """没有关联 Bug 时不处理。"""
        integration = BugIntegration(auto_resolve_on_pass=True)
        exec_item = TestExecution(
            id=999, case_id=10, run_id=5, case_summary="test_login",
            status=ExecutionStatus.PASSED,
        )

        result = integration.resolve_bug_on_pass(exec_item)
        assert result is False

    def test_auto_resolve_disabled(self):
        """auto_resolve_on_pass=False 时直接返回 False。"""
        integration = BugIntegration(auto_resolve_on_pass=False)
        exec_item = TestExecution(
            id=1, case_id=10, run_id=5, case_summary="test_login",
            status=ExecutionStatus.PASSED,
            bug_ids=["PROJ-123"],
        )

        result = integration.resolve_bug_on_pass(exec_item)
        assert result is False

    def test_build_bug_description(self):
        """Bug 描述构造。"""
        exec_item = TestExecution(
            id=42, case_id=10, run_id=5, case_summary="test_login_fails",
            status=ExecutionStatus.FAILED, run_summary="Sprint 20",
            comments=["AssertionError: expected 200 got 403"],
        )

        desc = BugIntegration._build_bug_description(exec_item, "Extra info here")

        assert "test_login_fails" in desc
        assert "42" in desc  # execution ID
        assert "Sprint 20" in desc
        assert "AssertionError" in desc
        assert "Extra info here" in desc
        assert "自动化测试失败报告" in desc
