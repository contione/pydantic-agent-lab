"""Interactive REPL session state, SQLite auto-save, and slash-command router."""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

import genai_prices
from pydantic_ai import ModelMessage
from pydantic_ai.usage import RunUsage
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent_lab.agent import DEFAULT_INSTRUCTIONS, StreamTurnResult
from agent_lab.compaction import (
    DEFAULT_COMPACT_THRESHOLD,
    CompactionOutcome,
    ContextBudget,
    compact_messages,
    compute_context_budget,
)
from agent_lab.deps import WorkspaceDeps
from agent_lab.mcp_client import LoadedMCPConfig, load_mcp_config
from agent_lab.model_factory import ModelFactory, ResolvedModel
from agent_lab.plugins import LoadedPlugin, PluginManager
from agent_lab.rules import build_dynamic_instructions, discover_rules_files
from agent_lab.skills import discover_skills
from agent_lab.storage import SessionStore, SessionSummary, StoredSession, new_session_id

StreamTurnRunner = Callable[
    [str, ResolvedModel, WorkspaceDeps, list[ModelMessage]],
    Awaitable[StreamTurnResult],
]
FooterFormatter = Callable[[str, float, RunUsage, float | None], str]


def estimate_turn_cost_usd(
    usage: RunUsage,
    *,
    provider: str,
    model_id: str,
) -> Decimal | None:
    """Estimate USD cost for a turn via `genai-prices`, returning None if unpriced."""
    try:
        calc = genai_prices.calc_price(usage, model_ref=model_id, provider_id=provider)
    except LookupError:
        return None
    return Decimal(calc.total_price)


@dataclass(frozen=True, slots=True)
class TurnUsageRecord:
    """Per-turn execution metrics for `/usage` breakdown table."""

    turn_no: int
    model_spec: str
    requests: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    elapsed_seconds: float
    ttft_seconds: float | None
    cost_usd: Decimal | None


@dataclass
class ChatSession:
    """Mutable state for an interactive multi-turn REPL conversation."""

    resolved: ResolvedModel
    deps: WorkspaceDeps
    factory: ModelFactory
    session_id: str = field(default_factory=new_session_id)
    title: str = ""
    store: SessionStore | None = None
    history: list[ModelMessage] = field(default_factory=list)
    usage: RunUsage = field(default_factory=RunUsage)
    turn_count: int = 0
    estimated_cost_usd: Decimal = field(default_factory=lambda: Decimal(0))
    has_unpriced_turns: bool = False
    compact_threshold: float = DEFAULT_COMPACT_THRESHOLD
    context_window_override: int | None = None
    turn_records: list[TurnUsageRecord] = field(default_factory=list)

    def context_budget(self) -> ContextBudget:
        """Compute current context window utilization for this session."""
        return compute_context_budget(
            self.history,
            model_id=self.resolved.spec.model_id,
            threshold=self.compact_threshold,
            context_window_override=self.context_window_override,
        )

    async def compact(self, *, focus: str | None = None, keep_recent: int = 2) -> CompactionOutcome:
        """Compact older history messages using the active model and persist to SQLite."""
        outcome = await compact_messages(
            self.history,
            model=self.resolved.model,
            focus=focus,
            keep_recent=keep_recent,
        )
        if outcome.summary:
            self.history = list(outcome.messages)
            self.save()
        return outcome

    def record_turn(self, turn: StreamTurnResult, *, user_prompt: str = "") -> None:
        """Persist updated message history, accumulate metrics, and auto-save to SQLite."""
        if not self.title and user_prompt.strip():
            self.title = user_prompt.strip().splitlines()[0][:80]
        self.history = list(turn.messages)
        self.usage.incr(turn.usage)
        self.turn_count += 1
        cost = estimate_turn_cost_usd(
            turn.usage,
            provider=self.resolved.spec.provider,
            model_id=self.resolved.spec.model_id,
        )
        if cost is None:
            self.has_unpriced_turns = True
        else:
            self.estimated_cost_usd += cost
        self.turn_records.append(
            TurnUsageRecord(
                turn_no=self.turn_count,
                model_spec=self.resolved.spec.canonical,
                requests=turn.usage.requests,
                input_tokens=turn.usage.input_tokens,
                output_tokens=turn.usage.output_tokens,
                total_tokens=turn.usage.total_tokens,
                elapsed_seconds=turn.elapsed_seconds,
                ttft_seconds=turn.ttft_seconds,
                cost_usd=cost,
            )
        )
        self.save()

    def save(self) -> None:
        """Persist the current session snapshot when a `SessionStore` is attached."""
        if self.store is None:
            return
        self.store.save_session(
            session_id=self.session_id,
            title=self.title or "(untitled)",
            model_spec=self.resolved.spec.canonical,
            workspace_root=self.deps.workspace_root,
            messages=self.history,
            turn_count=self.turn_count,
            usage=self.usage,
            estimated_cost_usd=self.estimated_cost_usd,
        )

    def load_stored(self, stored: StoredSession) -> str | None:
        """Restore session state from a persisted `StoredSession`.

        Returns a warning note if the stored model could not be re-activated.
        """
        self.session_id = stored.id
        self.title = stored.title
        self.history = list(stored.messages)
        self.turn_count = stored.turn_count
        self.usage = RunUsage(
            requests=stored.usage.requests,
            input_tokens=stored.usage.input_tokens,
            output_tokens=stored.usage.output_tokens,
        )
        self.estimated_cost_usd = stored.estimated_cost_usd
        self.has_unpriced_turns = False

        if stored.model_spec != self.resolved.spec.canonical:
            try:
                self.resolved = self.factory.create(stored.model_spec)
            except ValueError as exc:
                return (
                    f"Kept current model '{self.resolved.spec.canonical}' "
                    f"(stored model '{stored.model_spec}' unavailable: {exc})"
                )
        return None

    def switch_model(self, model_spec: str) -> ResolvedModel:
        """Hot-swap the active model while preserving conversation history."""
        new_resolved = self.factory.create(model_spec=model_spec)
        self.resolved = new_resolved
        if self.history:
            self.save()
        return new_resolved

    def clear_history(self) -> None:
        """Clear message history and start a fresh session ID without overwriting old sessions."""
        self.history.clear()
        self.session_id = new_session_id()
        self.title = ""


SLASH_COMMANDS: tuple[tuple[str, str], ...] = (
    ("/help", "Show available slash commands"),
    ("/model [spec]", "Show current model or hot-swap model without losing context"),
    ("/context", "Show context window usage bar and auto-compaction threshold"),
    ("/compact [focus]", "Summarize older turns to shrink context window usage"),
    ("/system_prompt [add <text>|reset]", "Inspect or update dynamic system prompt & AGENTS.md rules"),
    ("/skills", "List discovered SKILL.md skills available for on-demand loading"),
    ("/mcp", "List configured MCP servers from mcp_servers.json"),
    ("/plugins [enable|disable <name>]", "List or toggle dynamically loaded plugins"),
    ("/sessions [n]", "List recent persisted sessions from SQLite (config.db)"),
    ("/resume <id>", "Resume a saved session by full ID or unique prefix"),
    ("/clear", "Clear conversation history and start a new session ID"),
    ("/cost", "Show session turns, token usage, and estimated USD cost"),
    ("/usage", "Show per-turn token, latency, and cost breakdown table"),
    ("/exit", "Exit the interactive chat session (alias: /quit)"),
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
        target = entry.url or (f"{entry.command} {' '.join(entry.args)}".strip() if entry.command else "-")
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


def _render_help(console: Console) -> None:
    table = Table(title="Slash Commands", header_style="bold cyan")
    table.add_column("Command", style="bold")
    table.add_column("Description")
    for cmd, desc in SLASH_COMMANDS:
        table.add_row(cmd, desc)
    console.print(table)


def _render_context(session: ChatSession, console: Console) -> None:
    budget = session.context_budget()
    color = "red" if budget.should_compact else ("yellow" if budget.ratio >= 0.5 else "green")
    table = Table(title="Context Window Monitor", header_style="bold cyan", show_header=False)
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Model", f"[cyan]{session.resolved.spec.canonical}[/cyan]")
    table.add_row("Messages", str(len(session.history)))
    table.add_row("Usage", f"[{color}]{budget.format_bar()}[/{color}]")
    table.add_row("Auto-Compact At", f"{budget.threshold:.0%}")
    console.print(table)


def _render_compaction_result(outcome: CompactionOutcome, console: Console, *, auto: bool = False) -> None:
    if not outcome.summary:
        console.print("[dim]History is already short; nothing to compact.[/dim]")
        return
    prefix = "Auto-compacted" if auto else "Compacted"
    console.print(
        f"[green]{prefix} history:[/green] "
        f"{outcome.before_messages} → {outcome.after_messages} msgs | "
        f"{outcome.before_tokens:,} → {outcome.after_tokens:,} tokens "
        f"[dim](saved {outcome.saved_tokens:,})[/dim]"
    )


def _render_usage(session: ChatSession, console: Console) -> None:
    if not session.turn_records:
        console.print("[dim]No turns recorded yet in this session.[/dim]")
        return

    table = Table(title="Per-Turn Usage Breakdown", header_style="bold cyan")
    table.add_column("#", justify="right", style="bold")
    table.add_column("Model")
    table.add_column("Reqs", justify="right")
    table.add_column("In", justify="right")
    table.add_column("Out", justify="right")
    table.add_column("Total", justify="right")
    table.add_column("Time", justify="right")
    table.add_column("Cost (USD)", justify="right")

    for rec in session.turn_records:
        cost_col = f"${rec.cost_usd:.6f}" if rec.cost_usd is not None else "-"
        table.add_row(
            str(rec.turn_no),
            rec.model_spec,
            str(rec.requests),
            f"{rec.input_tokens:,}",
            f"{rec.output_tokens:,}",
            f"{rec.total_tokens:,}",
            f"{rec.elapsed_seconds:.2f}s",
            cost_col,
        )

    table.add_section()
    table.add_row(
        "Total",
        f"{len(session.turn_records)} turns",
        str(session.usage.requests),
        f"{session.usage.input_tokens:,}",
        f"{session.usage.output_tokens:,}",
        f"{session.usage.total_tokens:,}",
        "-",
        f"${session.estimated_cost_usd:.6f}",
        style="bold",
    )
    console.print(table)


def _render_cost(session: ChatSession, console: Console) -> None:
    budget = session.context_budget()
    table = Table(title="Session Usage & Cost", header_style="bold cyan", show_header=False)
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Session ID", f"[cyan]{session.session_id}[/cyan]")
    table.add_row("Active Model", f"[cyan]{session.resolved.spec.canonical}[/cyan]")
    table.add_row("Turns", str(session.turn_count))
    table.add_row("History Messages", str(len(session.history)))
    table.add_row("Context Window", budget.format_bar(width=16))
    table.add_row("Requests", str(session.usage.requests))
    table.add_row("Input Tokens", str(session.usage.input_tokens))
    table.add_row("Output Tokens", str(session.usage.output_tokens))
    table.add_row("Total Tokens", str(session.usage.total_tokens))
    cost_str = f"${session.estimated_cost_usd:.6f}"
    if session.has_unpriced_turns:
        cost_str += " [dim](partial: model pricing unavailable for some turns)[/dim]"
    table.add_row("Estimated Cost", cost_str)
    console.print(table)


def handle_slash_command(raw: str, session: ChatSession, console: Console) -> bool:
    """Execute a slash command. Returns True to keep running, False to exit REPL."""
    parts = raw.strip().split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/exit", "/quit"):
        console.print("[dim]Bye! Session ended.[/dim]")
        return False

    if cmd == "/help":
        _render_help(console)
        return True

    if cmd == "/clear":
        session.clear_history()
        console.print(
            f"[green]Conversation history cleared.[/green] "
            f"[dim]New session ID: {session.session_id}[/dim]"
        )
        return True

    if cmd == "/cost":
        _render_cost(session, console)
        return True

    if cmd == "/usage":
        _render_usage(session, console)
        return True

    if cmd == "/context":
        _render_context(session, console)
        return True

    if cmd == "/compact":
        with console.status("[cyan]Compacting conversation history...[/cyan]"):
            outcome = asyncio.run(session.compact(focus=arg or None))
        _render_compaction_result(outcome, console, auto=False)
        return True

    if cmd == "/system_prompt":
        if arg.lower() == "reset":
            session.deps = dataclasses.replace(session.deps, extra_instructions="")
            console.print("[green]Custom session instructions cleared.[/green]")
            return True
        if arg.lower().startswith("add "):
            extra = arg[4:].strip()
            existing = session.deps.extra_instructions
            combined = f"{existing}\n{extra}".strip() if existing else extra
            session.deps = dataclasses.replace(session.deps, extra_instructions=combined)
            console.print("[green]Appended custom session instruction.[/green]")
            return True

        rules = discover_rules_files(session.deps.workspace_root)
        sources = ", ".join(f"{r.scope}:{r.path.name}" for r in rules) if rules else "none"
        full_prompt = f"{DEFAULT_INSTRUCTIONS}\n\n{build_dynamic_instructions(session.deps)}"
        console.print(
            Panel(
                full_prompt,
                title=f"Dynamic System Prompt (rules: {sources})",
                border_style="cyan",
            )
        )
        return True

    if cmd == "/skills":
        skills = discover_skills(session.deps.workspace_root)
        if not skills:
            console.print("[dim]No skills discovered.[/dim]")
            return True
        table = Table(title="Discovered Skills (SKILL.md)", header_style="bold cyan")
        table.add_column("Name", style="bold")
        table.add_column("Source")
        table.add_column("Description")
        for name in sorted(skills):
            meta = skills[name]
            table.add_row(meta.name, meta.source, meta.description)
        console.print(table)
        return True

    if cmd == "/mcp":
        loaded = load_mcp_config(session.deps.workspace_root)
        render_mcp_table(loaded, console)
        return True

    if cmd == "/plugins":
        manager = PluginManager(session.deps.workspace_root)
        sub = arg.split(maxsplit=1)
        if len(sub) == 2 and sub[0].lower() in ("enable", "disable"):
            enable_flag = sub[0].lower() == "enable"
            target_name = sub[1].strip()
            manager.set_enabled(target_name, enabled=enable_flag)
            verb = "Enabled" if enable_flag else "Disabled"
            console.print(f"[green]{verb} plugin[/green] [cyan]{target_name}[/cyan].")
            return True
        render_plugins_table(manager.discover(), console)
        return True

    if cmd == "/sessions":
        if session.store is None:
            console.print("[yellow]Session persistence is disabled for this session.[/yellow]")
            return True
        limit = 20
        if arg:
            try:
                limit = int(arg)
            except ValueError:
                console.print(f"[bold red]Invalid limit:[/bold red] '{arg}' is not an integer.")
                return True
        render_sessions_table(
            session.store.list_sessions(limit=limit),
            console,
            active_session_id=session.session_id,
        )
        return True

    if cmd == "/resume":
        if session.store is None:
            console.print("[yellow]Session persistence is disabled for this session.[/yellow]")
            return True
        if not arg:
            console.print("[yellow]Usage: /resume <session_id> (see /sessions)[/yellow]")
            return True
        try:
            stored = session.store.load_session(arg)
        except ValueError as exc:
            console.print(f"[bold red]Resume failed:[/bold red] {exc}")
            return True
        if stored is None:
            console.print(f"[bold red]Session not found:[/bold red] '{arg}'")
            return True
        warn = session.load_stored(stored)
        console.print(
            f"[green]Resumed session[/green] [cyan]{stored.id}[/cyan] "
            f"({stored.turn_count} turns, {len(stored.messages)} messages): {stored.title}"
        )
        if warn:
            console.print(f"[yellow]Note:[/yellow] {warn}")
        return True

    if cmd == "/model":
        if not arg:
            console.print(f"Current model: [cyan]{session.resolved.spec.canonical}[/cyan]")
            if session.deps.config.aliases:
                aliases = ", ".join(sorted(session.deps.config.aliases))
                console.print(f"[dim]Configured aliases: {aliases}[/dim]")
            return True

        try:
            switched = session.switch_model(arg)
        except ValueError as exc:
            console.print(f"[bold red]Model switch failed:[/bold red] {exc}")
            return True

        console.print(
            f"[green]Switched model to[/green] [cyan]{switched.spec.canonical}[/cyan] "
            f"[dim](preserved {len(session.history)} history messages)[/dim]"
        )
        return True

    console.print(f"[yellow]Unknown command '{cmd}'. Type /help for available commands.[/yellow]")
    return True


def run_chat_repl(
    *,
    session: ChatSession,
    console: Console,
    run_turn: StreamTurnRunner,
    format_footer: FooterFormatter,
    input_fn: Callable[[str], str] | None = None,
) -> None:
    """Run the interactive multi-turn chat REPL loop."""
    resumed_note = (
        f" [green](resumed: {session.turn_count} turns, {len(session.history)} messages)[/green]"
        if session.history
        else ""
    )
    console.print(
        Panel.fit(
            f"Session   : [bold cyan]{session.session_id}[/bold cyan]{resumed_note}\n"
            f"Model     : [bold cyan]{session.resolved.spec.canonical}[/bold cyan]\n"
            f"Workspace : [dim]{session.deps.workspace_root}[/dim]\n"
            f"Permission: [yellow]{session.deps.permission_mode}[/yellow]\n"
            "Commands  : [dim]/help  /model  /context  /compact  /sessions  /resume  /clear  /cost  /exit[/dim]",
            title="🐶 mini-pup chat (REPL)",
            border_style="cyan",
        )
    )

    read_line = input_fn or console.input

    while True:
        try:
            raw = read_line("\n[bold green]you>[/bold green] ")
        except EOFError:
            console.print("\n[dim]Bye! Session ended.[/dim]")
            break
        except KeyboardInterrupt:
            console.print("\n[dim]Input cancelled. Type /exit to quit.[/dim]")
            continue

        text = raw.strip()
        if not text:
            continue

        if text.startswith("/"):
            if not handle_slash_command(text, session, console):
                break
            continue

        try:
            turn = asyncio.run(
                run_turn(text, session.resolved, session.deps, session.history)
            )
        except (KeyboardInterrupt, asyncio.CancelledError):
            console.print("\n[yellow]Turn interrupted. Context preserved.[/yellow]")
            continue
        except Exception as exc:  # noqa: BLE001
            console.print(f"\n[bold red]Error:[/bold red] {exc}")
            continue

        session.record_turn(turn, user_prompt=text)
        budget = session.context_budget()
        console.print()
        console.print(
            format_footer(
                session.resolved.spec.canonical,
                turn.elapsed_seconds,
                turn.usage,
                turn.ttft_seconds,
            )
            + f" [dim]| ctx={budget.ratio * 100:.1f}% ({budget.used_tokens:,}/{budget.context_window:,})[/dim]"
        )

        if budget.should_compact:
            console.print(
                f"[yellow]Context reached {budget.ratio:.0%} (threshold {budget.threshold:.0%}); "
                "running auto-compaction...[/yellow]"
            )
            with console.status("[cyan]Auto-compacting conversation history...[/cyan]"):
                outcome = asyncio.run(session.compact())
            _render_compaction_result(outcome, console, auto=True)
