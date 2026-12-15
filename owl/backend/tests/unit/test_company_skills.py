import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, patch

from app.core.company_skills import (
    COMPANY_SKILL_NAMES,
    COMPANY_SKILL_ROOT,
    load_company_skill_instructions,
    select_company_skill_names,
)
from app.core.project_intelligence import build_project_intelligence_report
from app.schemas.project_intelligence import (
    DelegatedPrincipal,
    ProjectIntelligenceReport,
    ProjectIntelligenceRequest,
    ProjectSource,
)


class CompanySkillTests(unittest.TestCase):
    def test_all_company_skills_have_matching_frontmatter_and_instructions(self):
        for skill_name in COMPANY_SKILL_NAMES:
            content = (COMPANY_SKILL_ROOT / skill_name / "SKILL.md").read_text(encoding="utf-8")
            self.assertTrue(content.startswith("---\n"))
            self.assertIn(f"name: {skill_name}\n", content)
            self.assertIn("description:", content)
            self.assertIn("## Procedure", content)
            self.assertIn("## Limits", content)

    def test_project_sources_select_delivery_and_company_reporting(self):
        selected = select_company_skill_names({"project", "issue"}, "Summarize status")
        self.assertIn("company-reporting", selected)
        self.assertIn("project-delivery-assessment", selected)
        self.assertNotIn("finance-analysis", selected)

    def test_finance_sources_do_not_select_people_workload_skill(self):
        selected = select_company_skill_names({"invoices", "expenses"}, "Summarize financials")
        self.assertIn("finance-analysis", selected)
        self.assertIn("company-reporting", selected)
        self.assertNotIn("workload-exceptions", selected)
        self.assertNotIn("project-delivery-assessment", selected)

    def test_schedule_and_workload_are_selected_independently(self):
        schedule_skills = select_company_skill_names({"projectReport"}, "Which weekly report is overdue?")
        self.assertIn("scheduled-expectation-checks", schedule_skills)

        workload_skills = select_company_skill_names({"todo", "standup"}, "Where is workload blocked?")
        self.assertIn("workload-exceptions", workload_skills)

    def test_loaded_instructions_include_only_selected_skill_bodies(self):
        instructions = load_company_skill_instructions({"invoices"}, "Summarize finance")
        self.assertIn("## finance-analysis", instructions)
        self.assertIn("## company-reporting", instructions)
        self.assertNotIn("## workload-exceptions", instructions)

    def test_company_analysis_passes_selected_skills_to_model(self):
        report = ProjectIntelligenceReport(
            project_id="atlas",
            question="What is blocked?",
            executive_summary="Atlas is blocked.",
            confidence=0.8,
            generated_at=datetime.now(timezone.utc),
        )
        structured_model = Mock()
        structured_model.ainvoke = AsyncMock(return_value=report)
        model = Mock()
        model.with_structured_output.return_value = structured_model
        request = ProjectIntelligenceRequest(
            request_id="skill-test",
            project_id="atlas",
            question="What is blocked?",
            requested_at=datetime.now(timezone.utc),
            principal=DelegatedPrincipal(subject_id="user-1", permissions=["view:execution"]),
            sources=[ProjectSource(source_type="project", source_id="atlas", data={"status": "Blocked"})],
        )

        with patch("app.core.project_intelligence.create_chat_model", return_value=model):
            import asyncio
            asyncio.run(build_project_intelligence_report(request))

        messages = structured_model.ainvoke.await_args.args[0]
        system_prompt = messages[0].content
        self.assertIn("## project-delivery-assessment", system_prompt)
        self.assertIn("## company-reporting", system_prompt)
        self.assertNotIn("## finance-analysis", system_prompt)


if __name__ == "__main__":
    unittest.main()