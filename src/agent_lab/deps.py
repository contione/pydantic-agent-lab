"""Strongly-typed dependency injection container (`WorkspaceDeps`) with approval hook."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from agent_lab.config import AppConfig

PermissionMode = Literal["read-only", "ask", "full"]
ApprovalHandler = Callable[[str, str], bool]
PermissionResolver = Callable[[], PermissionMode]


@dataclass(frozen=True, slots=True)
class WorkspaceDeps:
    """Runtime dependencies injected into agents via `RunContext[WorkspaceDeps]`."""

    workspace_root: Path = field(default_factory=Path.cwd)
    permission_mode: PermissionMode = "ask"
    config: AppConfig = field(default_factory=AppConfig)
    approval_handler: ApprovalHandler | None = None
    permission_resolver: PermissionResolver | None = None
    extra_instructions: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "workspace_root", self.workspace_root.expanduser().resolve())

    @property
    def effective_permission_mode(self) -> PermissionMode:
        """Return live permission mode (delegating to `permission_resolver` when set)."""
        if self.permission_resolver is not None:
            return self.permission_resolver()
        return self.permission_mode

    @property
    def can_write(self) -> bool:
        """Return True if the current permission mode allows file/shell mutations."""
        return self.effective_permission_mode != "read-only"

    def request_approval(self, action: str, detail: str) -> bool:
        """Ask the configured human-in-the-loop handler for confirmation (defaults to False)."""
        if self.approval_handler is None:
            return False
        return bool(self.approval_handler(action, detail))

    def context_summary(self) -> str:
        """Format workspace runtime context for dynamic agent instructions."""
        mode = self.effective_permission_mode
        return (
            f"Workspace root: {self.workspace_root}\n"
            f"Permission mode: {mode} "
            f"(writes {'allowed' if mode != 'read-only' else 'forbidden'})\n"
            f"Default model: {self.config.default_model}"
        )
