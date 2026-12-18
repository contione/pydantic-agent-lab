"""Day 12: Upward `AGENTS.md` rule discovery and dynamic system prompt assembly."""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from pathlib import Path

from agent_lab.deps import WorkspaceDeps
from agent_lab.skills import discover_skills, format_skills_index

GLOBAL_RULES_PATH = Path.home() / ".contione" / "AGENTS.md"
RULE_FILENAMES: tuple[str, ...] = ("AGENTS.md",)
MAX_RULE_CHARS_PER_FILE = 12_000


@dataclass(frozen=True, slots=True)
class LoadedRuleFile:
    """A discovered rules markdown file and its bounded content."""

    path: Path
    scope: str  # "global" or "project"
    content: str


def _find_git_root(start: Path) -> Path | None:
    current = start.resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def discover_rules_files(
    workspace_root: Path,
    *,
    global_rules_path: Path = GLOBAL_RULES_PATH,
) -> list[LoadedRuleFile]:
    """Discover global `~/.mini_pup/AGENTS.md` plus project `AGENTS.md` files upward to git root.

    Ordering is outer-to-inner (global -> repo root -> nested subdir) so more specific
    project rules naturally override broader ones.
    """
    loaded: list[LoadedRuleFile] = []
    seen: set[Path] = set()

    if global_rules_path.is_file():
        resolved_global = global_rules_path.resolve()
        seen.add(resolved_global)
        try:
            text = resolved_global.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            text = ""
        if text:
            loaded.append(
                LoadedRuleFile(
                    path=resolved_global,
                    scope="global",
                    content=text[:MAX_RULE_CHARS_PER_FILE],
                )
            )

    root = workspace_root.expanduser().resolve()
    stop_at = _find_git_root(root)
    chain: list[Path] = []
    for candidate in (root, *root.parents):
        chain.append(candidate)
        if stop_at is not None and candidate == stop_at:
            break
        if stop_at is None and len(chain) >= 4:
            break

    # Outer -> inner so subdir AGENTS.md comes last (highest precedence)
    for directory in reversed(chain):
        for filename in RULE_FILENAMES:
            rule_file = directory / filename
            if rule_file.is_file():
                resolved = rule_file.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                try:
                    text = resolved.read_text(encoding="utf-8", errors="replace").strip()
                except OSError:
                    continue
                if text:
                    loaded.append(
                        LoadedRuleFile(
                            path=resolved,
                            scope="project",
                            content=text[:MAX_RULE_CHARS_PER_FILE],
                        )
                    )

    return loaded


def build_dynamic_instructions(
    deps: WorkspaceDeps,
    *,
    global_rules_path: Path = GLOBAL_RULES_PATH,
) -> str:
    """Assemble runtime environment metadata, discovered `AGENTS.md` rules, and user overrides."""
    env_section = (
        "## Runtime Environment\n"
        f"{deps.context_summary()}\n"
        f"OS: {platform.system()} {platform.release()} | Python: {sys.version.split()[0]}"
    )
    sections: list[str] = [env_section]

    rules = discover_rules_files(deps.workspace_root, global_rules_path=global_rules_path)
    if rules:
        rule_blocks = [
            f"### Rules ({item.scope}: {item.path})\n{item.content}" for item in rules
        ]
        sections.append(
            "## Project & Global Rules (MUST FOLLOW)\n" + "\n\n".join(rule_blocks)
        )

    if deps.extra_instructions.strip():
        sections.append(f"## Session Custom Instructions\n{deps.extra_instructions.strip()}")

    skills_index = format_skills_index(discover_skills(deps.workspace_root))
    if skills_index:
        sections.append(skills_index)

    return "\n\n".join(sections)
