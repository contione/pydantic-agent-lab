"""Shared Rich terminal UI helpers (streaming Markdown, diff panels, status tables)."""

from __future__ import annotations

from pydantic_ai.usage import RunUsage
from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape as escape_markup
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from agent_lab.mcp_client import LoadedMCPConfig
from agent_lab.plugins import LoadedPlugin
from agent_lab.storage import SessionSummary


class MarkdownBlockSplitter:
    """Incrementally splits streamed Markdown into completed blocks for zero-duplication rendering."""

    def __init__(self) -> None:
        self._line_buf: str = ""
        self._block_lines: list[str] = []
        self._fence: tuple[str, int] | None = None

    def feed(self, chunk: str) -> list[str]:
        """Consume a delta chunk and return any newly completed Markdown blocks."""
        self._line_buf += chunk
        completed: list[str] = []

        while "\n" in self._line_buf:
            line, self._line_buf = self._line_buf.split("\n", 1)
            stripped = line.lstrip()
            self._block_lines.append(line)

            if self._fence is None:
                if stripped.startswith(("```", "~~~")):
                    char = stripped[0]
                    fence_len = len(stripped) - len(stripped.lstrip(char))
                    self._fence = (char, fence_len)
                elif stripped == "" and any(item.strip() for item in self._block_lines):
                    completed.append("\n".join(self._block_lines).strip())
                    self._block_lines.clear()
            else:
                fence_char, fence_len = self._fence
                trimmed = stripped.rstrip()
                if (
                    len(trimmed) >= fence_len
                    and set(trimmed) == {fence_char}
                ):
                    self._fence = None
                    completed.append("\n".join(self._block_lines).strip())
                    self._block_lines.clear()

        return completed

    def flush(self) -> str | None:
        """Return any remaining unemitted Markdown content."""
        if self._line_buf:
            self._block_lines.append(self._line_buf)
            self._line_buf = ""
        self._fence = None
        remaining = "\n".join(self._block_lines).strip()
        self._block_lines.clear()
        return remaining or None


def render_markdown(text: str) -> Markdown:
    """Render Markdown with Rich's native Markdown renderer."""
    return Markdown(text)


def format_usage_footer(
    *,
    model_name: str,
    elapsed: float,
    usage: RunUsage,
    ttft: float | None = None,
) -> str:
    """Format dimmed run metrics footer line."""
    parts = [f"model={model_name}", f"time={elapsed:.2f}s"]
    if ttft is not None:
        parts.append(f"ttft={ttft:.2f}s")
    parts.extend(
        [
            f"requests={usage.requests}",
            f"in={usage.input_tokens}",
            f"out={usage.output_tokens}",
            f"total={usage.total_tokens}",
        ]
    )
    return f"[dim]{' | '.join(parts)}[/dim]"


def render_diff_panel(diff_text: str, *, title: str = "diff") -> Panel:
    """Render a colored unified diff inside a Rich Panel."""
    return Panel(
        Syntax(diff_text, "diff", theme="monokai", word_wrap=False),
        title=f"[bold magenta]{escape_markup(title)}[/bold magenta]",
        border_style="magenta",
        expand=False,
    )


def render_sessions_table(
    sessions: list[SessionSummary],
    console: Console,
    *,
    active_session_id: str | None = None,
) -> None:
    """Render persisted sessions as a Rich Table."""
    if not sessions:
        console.print("[dim]No saved sessions found yet.[/dim]")
        return

    table = Table(title="Saved Sessions (config.db)", header_style="bold cyan")
    table.add_column("ID", style="bold")
    table.add_column("Title")
    table.add_column("Model")
    table.add_column("Turns", justify="right")
    table.add_column("Tokens", justify="right")
    table.add_column("Updated (UTC)")

    for item in sessions:
        marker = " *" if active_session_id and item.id == active_session_id else ""
        table.add_row(
            f"{item.id}{marker}",
            item.title,
            item.model_spec,
            str(item.turn_count),
            str(item.total_tokens),
            item.updated_at,
        )
    console.print(table)


def render_mcp_table(loaded: LoadedMCPConfig, console: Console) -> None:
    """Render configured MCP servers as a Rich Table."""
    if not loaded.servers:
        console.print(
            "[dim]No MCP servers configured (add `mcp_servers.json` in workspace or `~/.mini_pup/`).[/dim]"
        )
        return
    table = Table(
        title=f"MCP Servers ({loaded.source_path})",
        header_style="bold cyan",
    )
    table.add_column("Server", style="bold")
    table.add_column("Transport")
    table.add_column("Enabled")
    table.add_column("Deferred")
    table.add_column("Target")
    for name, entry in sorted(loaded.servers.items()):
        target = entry.url or (
            f"{entry.command} {' '.join(entry.args)}".strip() if entry.command else "-"
        )
        table.add_row(
            name,
            entry.transport_kind,
            "[green]yes[/green]" if entry.enabled else "[dim]no[/dim]",
            "yes" if entry.defer_loading else "no",
            target,
        )
    console.print(table)


def render_plugins_table(plugins: dict[str, LoadedPlugin], console: Console) -> None:
    """Render discovered plugins as a Rich Table."""
    if not plugins:
        console.print("[dim]No plugins discovered (add *.py files to ~/.mini_pup/plugins/).[/dim]")
        return
    table = Table(title="Discovered Plugins", header_style="bold cyan")
    table.add_column("Plugin", style="bold")
    table.add_column("Source")
    table.add_column("Status")
    table.add_column("Description")
    for name in sorted(plugins):
        item = plugins[name]
        status_str = "[green]enabled[/green]" if item.enabled else "[yellow]disabled[/yellow]"
        table.add_row(item.name, item.source, status_str, item.description)
    console.print(table)
