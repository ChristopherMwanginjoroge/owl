from pathlib import Path
import re

import yaml


COMPANY_SKILL_ROOT = Path(__file__).resolve().parents[1] / "skills"
COMPANY_SKILL_NAMES = (
    "project-delivery-assessment",
    "scheduled-expectation-checks",
    "finance-analysis",
    "workload-exceptions",
    "company-reporting",
)

_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_FINANCE_TYPES = {"finance", "invoice", "invoices", "payment", "payments", "expense", "expenses", "budget", "budgets", "cash_advance", "cash_advances", "capital"}
_DELIVERY_TYPES = {"project", "projectmilestone", "projectupdate", "projectreport", "issue", "todo", "todos", "standup", "standups", "overdueproject", "overduetodo"}
_SCHEDULE_TYPES = {"schedule", "expectedreport", "missedreport", "scheduledreport", "reportoccurrence"}
_WORKLOAD_TYPES = {"people", "person", "todo", "todos", "standup", "standups", "overduetodo"}


class CompanySkillError(ValueError):
    """Raised when a required company skill is missing or malformed."""


def select_company_skill_names(source_types: set[str], question: str) -> tuple[str, ...]:
    normalized_types = {value.strip().lower().replace("-", "").replace("_", "") for value in source_types}
    normalized_question = question.lower()
    selected = ["company-reporting"]

    if normalized_types & {value.replace("_", "") for value in _DELIVERY_TYPES}:
        selected.append("project-delivery-assessment")
    if normalized_types & {value.replace("_", "") for value in _SCHEDULE_TYPES} or re.search(
        r"\b(due|missed|expected|schedule|daily|weekly|late|overdue)\b",
        normalized_question,
    ):
        selected.append("scheduled-expectation-checks")
    if normalized_types & {value.replace("_", "") for value in _FINANCE_TYPES} or re.search(
        r"\b(finance|financial|invoice|revenue|expense|budget|cash flow|runway)\b",
        normalized_question,
    ):
        selected.append("finance-analysis")
    if normalized_types & {value.replace("_", "") for value in _WORKLOAD_TYPES} or re.search(
        r"\b(workload|overdue|falling behind|capacity|people|team)\b",
        normalized_question,
    ):
        selected.append("workload-exceptions")
    if normalized_types & {value.replace("_", "") for value in _DELIVERY_TYPES} and "project-delivery-assessment" not in selected:
        selected.append("project-delivery-assessment")

    return tuple(name for name in COMPANY_SKILL_NAMES if name in selected)


def load_company_skill_instructions(source_types: set[str], question: str) -> str:
    selected = select_company_skill_names(source_types, question)
    sections = []
    for skill_name in selected:
        skill_path = COMPANY_SKILL_ROOT / skill_name / "SKILL.md"
        try:
            content = skill_path.read_text(encoding="utf-8")
        except OSError as error:
            raise CompanySkillError(f"Company skill is unavailable: {skill_name}.") from error

        match = _FRONTMATTER.match(content)
        try:
            metadata = yaml.safe_load(match.group(1)) if match else None
        except yaml.YAMLError as error:
            raise CompanySkillError(f"Company skill metadata is invalid: {skill_name}.") from error
        if (
            not isinstance(metadata, dict)
            or metadata.get("name") != skill_name
            or not isinstance(metadata.get("description"), str)
            or not metadata["description"].strip()
        ):
            raise CompanySkillError(f"Company skill metadata is invalid: {skill_name}.")
        instructions = content[match.end():].strip() if match else ""
        if not instructions:
            raise CompanySkillError(f"Company skill is empty: {skill_name}.")
        sections.append(f"## {skill_name}\n{instructions}")

    return "\n\n".join(sections)