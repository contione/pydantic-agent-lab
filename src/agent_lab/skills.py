"""Day 13: On-demand `SKILL.md` discovery (frontmatter index + `load_skill` tool)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic_ai import RunContext
from pydantic_ai.toolsets import FunctionToolset

from agent_lab.deps import WorkspaceDeps

USER_SKILLS_DIR = Path.home() / ".contione" / "skills"
_PACKAGED_SKILLS_DIR = Path(__file__).resolve().parent / "_builtin" / "skills"
BUILTIN_SKILLS_DIR = (
    _PACKAGED_SKILLS_DIR
    if _PACKAGED_SKILLS_DIR.is_dir()
    else Path(__file__).resolve().parents[2] / "skills"
)


@dataclass(frozen=True, slots=True)
class SkillMeta:
    """Lightweight YAML frontmatter metadata for a discovered skill."""

    name: str
    description: str
    path: Path
    source: str


def parse_skill_frontmatter(skill_file: Path, *, source: str) -> SkillMeta | None:
    """Parse `name` and `description` from a `SKILL.md` YAML frontmatter block."""
    try:
        text = skill_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None

    closing_idx: int | None = None
    for idx, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            closing_idx = idx
            break
    if closing_idx is None:
        return None

    try:
        raw_meta = yaml.safe_load("\n".join(lines[1:closing_idx]))
    except yaml.YAMLError:
        return None
    if not isinstance(raw_meta, dict):
        return None

    meta = {str(k).strip().lower(): str(v).strip() for k, v in raw_meta.items() if v is not None}

    name = meta.get("name", "").strip() or skill_file.parent.name
    description = meta.get("description", "").strip()
    if not name or not description:
        return None

    return SkillMeta(
        name=name,
        description=description,
        path=skill_file.resolve(),
        source=source,
    )


def discover_skills(
    workspace_root: Path,
    *,
    user_skills_dir: Path = USER_SKILLS_DIR,
    builtin_skills_dir: Path = BUILTIN_SKILLS_DIR,
) -> dict[str, SkillMeta]:
    """Scan built-in, user global, and workspace skill directories (later overrides earlier)."""
    roots: list[tuple[str, Path]] = [
        ("builtin", builtin_skills_dir),
        ("user", user_skills_dir),
        ("workspace", workspace_root / "skills"),
        ("workspace", workspace_root / ".contione" / "skills"),
        ("workspace", workspace_root / ".mini_pup" / "skills"),
    ]
    found: dict[str, SkillMeta] = {}
    for source, directory in roots:
        if not directory.is_dir():
            continue
        for skill_file in sorted(directory.glob("*/SKILL.md")):
            parsed = parse_skill_frontmatter(skill_file, source=source)
            if parsed is not None:
                found[parsed.name] = parsed
    return found


def format_skills_index(skills: dict[str, SkillMeta]) -> str:
    """Format a compact index of available skills for dynamic instructions (low token cost)."""
    if not skills:
        return ""
    lines = [
        "## Available Skills (On-Demand)",
        "Only lightweight metadata is loaded here. Call `load_skill(name)` when a task matches:",
    ]
    for name in sorted(skills):
        meta = skills[name]
        lines.append(f"- `{meta.name}`: {meta.description}")
    return "\n".join(lines)


skills_toolset: FunctionToolset[WorkspaceDeps] = FunctionToolset(
    id="skills",
    instructions="Call `load_skill(name)` to load the full instructions of a matching skill on demand.",
)


@skills_toolset.tool
def load_skill(ctx: RunContext[WorkspaceDeps], name: str) -> str:
    """Load the full `SKILL.md` instructions for a discovered skill by name.

    Args:
        name: Skill identifier listed in the Available Skills index (e.g. 'code-review').
    """
    skills = discover_skills(ctx.deps.workspace_root)
    meta = skills.get(name.strip())
    if meta is None:
        available = ", ".join(sorted(skills)) or "(none)"
        return f"Error: skill '{name}' not found. Available skills: {available}."
    try:
        content = meta.path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as exc:
        return f"Error reading skill '{name}': {exc}"
    return f"# Loaded Skill: {meta.name} ({meta.path})\n\n{content}"
