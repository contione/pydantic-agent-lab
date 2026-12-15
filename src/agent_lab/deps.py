"""Day 4: Strongly-typed dependency injection container (`WorkspaceDeps`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from agent_lab.config import AppConfig

PermissionMode = Literal["read-only", "ask", "full"]


@dataclass(frozen=True, slots=True)
class WorkspaceDeps:
    """Runtime dependencies injected into agents via `RunContext[WorkspaceDeps]`."""

    workspace_root: Path = field(default_factory=Path.cwd)
    permission_mode: PermissionMode = "ask"
    config: AppConfig = field(default_factory=AppConfig)

    def __post_init__(self) -> None:
        object.__setattr__(self, "workspace_root", self.workspace_root.expanduser().resolve())

    @property
    def can_write(self) -> bool:
        """Return True if the current permission mode allows file/shell mutations."""
        return self.permission_mode != "read-only"

    def context_summary(self) -> str:
        """Format workspace runtime context for dynamic agent instructions."""
        return (
            f"Workspace root: {self.workspace_root}\n"
            f"Permission mode: {self.permission_mode} "
            f"(writes {'allowed' if self.can_write else 'forbidden'})\n"
            f"Default model: {self.config.default_model}"
        )
