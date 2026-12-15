"""测试报告生成器。"""

from app.test_management.models import ExecutionStatus, TestExecution, TestRun
from app.test_management.report_sync import ReportGenerator


class TestReportGenerator:
    def _make_run(self, run_id: int = 1, summary: str = "Test Run") -> TestRun:
        return TestRun(id=run_id, summary=summary, build_name="build-001")

    def _make_executions(self, count: int = 5) -> list[TestExecution]:
        execs = []
        for i in range(count):
            status = ExecutionStatus.PASSED
            if i == 2:
                status = ExecutionStatus.FAILED
            elif i == 3:
                status = ExecutionStatus.SKIPPED
            execs.append(TestExecution(
                id=i + 1,
                case_id=100 + i,
                case_summary=f"test_case_{i}",
                run_id=1,
                status=status,
                duration_seconds=1.5 + i * 0.1,
            ))
        return execs

    def test_generate_run_report_html_basic(self):
        gen = ReportGenerator()
        run = self._make_run()
        execs = self._make_executions(5)

        html = gen.generate_run_report_html(run, execs)

        assert "Test Run" in html
        assert "test_case_0" in html
        assert "PASSED" in html
        assert "FAILED" in html
        assert "SKIPPED" in html
        assert "通过率" in html
        assert "<html " in html or "<html>" in html
        assert "</html>" in html

    def test_generate_run_report_html_empty(self):
        gen = ReportGenerator()
        run = self._make_run()
        html = gen.generate_run_report_html(run, [])

        assert "0" in html  # total should be 0
        assert "0.0%" in html  # pass rate 0%

    def test_generate_run_report_html_pass_rate(self):
        gen = ReportGenerator()
        run = self._make_run()
        execs = self._make_executions(10)

        html = gen.generate_run_report_html(run, execs)
        # 10 execs: indexes 2=failed, 3=skipped => 8 passed, 1 failed, 1 skipped = 80%
        assert "80.0%" in html

    def test_to_storage_format_extracts_body(self):
        gen = ReportGenerator()
        html = "<html><head></head><body><p>Hello</p></body></html>"
        storage = gen.to_storage_format(html)
        assert "<html>" not in storage
        assert "<body>" not in storage
        assert "<p>Hello</p>" in storage

    def test_to_storage_format_plain_passthrough(self):
        gen = ReportGenerator()
        html = "<p>Just content</p>"
        storage = gen.to_storage_format(html)
        assert storage == html

    def test_generate_plan_report_html(self):
        from app.test_management.models import TestPlan

        gen = ReportGenerator()
        plan = TestPlan(
            id=1,
            name="Regression Plan",
            product_name="Yunxuan AI",
            product_version_name="0.1.0",
            case_count=42,
        )
        runs = [
            TestRun(id=1, summary="Run 1", build_name="b1", total_cases=10),
            TestRun(id=2, summary="Run 2", build_name="b2", total_cases=15),
        ]

        html = gen.generate_plan_report_html(plan, runs)
        assert "Regression Plan" in html
        assert "Run 1" in html
        assert "Yunxuan AI" in html
