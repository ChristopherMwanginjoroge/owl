from pathlib import Path
import re
from typing import Final

import yaml
from deepagents.backends.protocol import FileData
from deepagents.backends.utils import create_file_data

SKILL_LIBRARY_ROOT: Final[Path] = Path(__file__).resolve().parents[1] / "skills"

SKILL_SOURCES: Final[dict[str, list[str]]] = {
    "supervisor": ["/skills/supervisor/"],
    "activity_reviewer": ["/skills/activity-reviewer/"],
    "pattern_analyst": ["/skills/pattern-analyst/"],
}

SKILL_DIRECTORY_BY_ROLE: Final[dict[str, str]] = {
    "supervisor": "supervisor",
    "activity_reviewer": "activity-reviewer",
    "pattern_analyst": "pattern-analyst",
}

SKILL_NAMES_BY_ROLE: Final[dict[str, tuple[str, ...]]] = {
    "supervisor": (
        "goal-alignment",
        "evidence-based-assessment",
        "pattern-analysis",
    ),
    "activity_reviewer": ("goal-alignment", "evidence-based-assessment"),
    "pattern_analyst": ("evidence-based-assessment", "pattern-analysis"),
}

_FRONTMATTER_PATTERN = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


class SkillLibraryError(ValueError):
    """Raised when a project-maintained skill file is missing or unreadable."""


def load_project_skill_files(*, include_specialists: bool = True) -> dict[str, FileData]:
    """Seed role-scoped virtual copies of project skills into a new StateBackend run."""
    files: dict[str, FileData] = {}
    roles = ("supervisor", "activity_reviewer", "pattern_analyst")
    if not include_specialists:
        roles = ("supervisor",)
    for role in roles:
        skill_names = SKILL_NAMES_BY_ROLE[role]
        for skill_name in skill_names:
            skill_path = SKILL_LIBRARY_ROOT / skill_name / "SKILL.md"
            try:
                content = skill_path.read_text(encoding="utf-8")
            except OSError as error:
                raise SkillLibraryError(
                    f"Project skill is unavailable: {skill_name}."
                ) from error
            if not content.strip():
                raise SkillLibraryError(f"Project skill is empty: {skill_name}.")

            virtual_path = (
                f"/skills/{SKILL_DIRECTORY_BY_ROLE[role]}/{skill_name}/SKILL.md"
            )
            frontmatter = _FRONTMATTER_PATTERN.match(content)
            try:
                metadata = yaml.safe_load(frontmatter.group(1)) if frontmatter else None
            except yaml.YAMLError as error:
                raise SkillLibraryError(
                    f"Project skill metadata is invalid: {skill_name}."
                ) from error
            name = metadata.get("name") if isinstance(metadata, dict) else None
            description = (
                metadata.get("description") if isinstance(metadata, dict) else None
            )
            if (
                not isinstance(name, str)
                or name != skill_name
                or len(name) > 64
                or re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) is None
                or not isinstance(description, str)
                or not description.strip()
                or len(description) > 1024
            ):
                raise SkillLibraryError(f"Project skill metadata is invalid: {skill_name}.")
            files[virtual_path] = create_file_data(content)
    return files
