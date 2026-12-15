"""Day 5: Interactive REPL session state and slash-command router."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

import genai_prices
from pydantic_ai import ModelMessage
from pydantic_ai.usage import RunUsage
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent_lab.agent import StreamTurnResult
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory, ResolvedModel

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


@dataclass
class ChatSession:
    """Mutable state for an interactive multi-turn REPL conversation."""

    resolved: ResolvedModel
    deps: WorkspaceDeps
    factory: ModelFactory
    history: list[ModelMessage] = field(default_factory=list)
    usage: RunUsage = field(default_factory=RunUsage)
    turn_count: int = 0
    estimated_cost_usd: Decimal = field(default_factory=lambda: Decimal(0))
    has_unpriced_turns: bool = False

    def record_turn(self, turn: StreamTurnResult) -> None:
        """Persist updated message history and accumulate token/cost metrics."""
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

    def switch_model(self, model_spec: str) -> ResolvedModel:
        """Hot-swap the active model while preserving conversation history."""
        new_resolved = self.factory.create(model_spec=model_spec)
        self.resolved = new_resolved
        return new_resolved

    def clear_history(self) -> None:
        """Clear message history to start a fresh topic without losing session totals."""
        self.history.clear()


SLASH_COMMANDS: tuple[tuple[str, str], ...] = (
    ("/help", "Show available slash commands"),
    ("/model [spec]", "Show current model or hot-swap model without losing context"),
    ("/clear", "Clear conversation history (start a fresh topic)"),
    ("/cost", "Show session turns, token usage, and estimated USD cost"),
    ("/exit", "Exit the interactive chat session (alias: /quit)"),
)


def _render_help(console: Console) -> None:
    table = Table(title="Slash Commands", header_style="bold cyan")
    table.add_column("Command", style="bold")
    table.add_column("Description")
    for cmd, desc in SLASH_COMMANDS:
        table.add_row(cmd, desc)
    console.print(table)


def _render_cost(session: ChatSession, console: Console) -> None:
    table = Table(title="Session Usage & Cost", header_style="bold cyan", show_header=False)
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Active Model", f"[cyan]{session.resolved.spec.canonical}[/cyan]")
    table.add_row("Turns", str(session.turn_count))
    table.add_row("History Messages", str(len(session.history)))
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
        console.print("[green]Conversation history cleared.[/green]")
        return True

    if cmd == "/cost":
        _render_cost(session, console)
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
    console.print(
        Panel.fit(
            f"Model     : [bold cyan]{session.resolved.spec.canonical}[/bold cyan]\n"
            f"Workspace : [dim]{session.deps.workspace_root}[/dim]\n"
            f"Permission: [yellow]{session.deps.permission_mode}[/yellow]\n"
            "Commands  : [dim]/help  /model <spec>  /clear  /cost  /exit[/dim]",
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

        session.record_turn(turn)
        console.print()
        console.print(
            format_footer(
                session.resolved.spec.canonical,
                turn.elapsed_seconds,
                turn.usage,
                turn.ttft_seconds,
            )
        )
