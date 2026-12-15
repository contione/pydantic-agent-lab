"""CLI entrypoint for mini-pup (evolves day by day over 21 days)."""

from __future__ import annotations

import asyncio
import dataclasses
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from pydantic_ai import ModelMessage
from pydantic_ai.usage import RunUsage
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from agent_lab import __version__
from agent_lab.agent import StreamTurnResult, ask_once, ask_stream
from agent_lab.config import has_secret, load_config
from agent_lab.deps import PermissionMode, WorkspaceDeps
from agent_lab.evals import builtin_eval_tasks, run_eval_suite
from agent_lab.intent import classify_intent
from agent_lab.mcp_client import build_mcp_toolsets, load_mcp_config
from agent_lab.model_factory import ModelFactory, ResolvedModel, is_builtin_provider
from agent_lab.pax_entry import build_pax_agent, launch_pax_tui
from agent_lab.plugins import PluginManager
from agent_lab.repl import (
    ChatSession,
    render_mcp_table,
    render_plugins_table,
    render_sessions_table,
    run_chat_repl,
)
from agent_lab.storage import SessionStore
from agent_lab.telemetry import TelemetryHandle, configure_telemetry, format_trace_tree
from agent_lab.web import create_web_app
from agent_lab.worktree import (
    WorktreeSession,
    create_worktree,
    remove_worktree,
    worktree_status_summary,
)

app = typer.Typer(
    name="mini-pup",
    help="A 21-day hands-on mini Coding Agent built on pydantic-ai.",
    no_args_is_help=True,
)
console = Console()


def resolve_model(
    *,
    model_spec: str | None = None,
    base_url: str | None = None,
    api_key_env: str | None = None,
    config_path: Path | None = None,
) -> ResolvedModel:
    """Load config and resolve a model spec via ModelFactory."""
    cfg = load_config(config_path=config_path)
    factory = ModelFactory(cfg)
    return factory.create(
        model_spec=model_spec,
        base_url=base_url,
        api_key_env=api_key_env,
    )


def _format_usage_footer(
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


class _MarkdownBlockSplitter:
    """Incrementally splits streamed Markdown into completed blocks for zero-duplication rendering."""

    def __init__(self) -> None:
        self._line_buf: str = ""
        self._block_lines: list[str] = []
        self._fence_char: str | None = None

    def feed(self, chunk: str) -> list[str]:
        """Consume a delta chunk and return any newly completed Markdown blocks."""
        self._line_buf += chunk
        completed: list[str] = []

        while "\n" in self._line_buf:
            line, self._line_buf = self._line_buf.split("\n", 1)
            stripped = line.lstrip()
            self._block_lines.append(line)

            if self._fence_char is None:
                if stripped.startswith(("```", "~~~")):
                    self._fence_char = stripped[:3]
                elif stripped == "" and any(item.strip() for item in self._block_lines):
                    completed.append("\n".join(self._block_lines).strip())
                    self._block_lines.clear()
            elif stripped.startswith(self._fence_char):
                self._fence_char = None
                completed.append("\n".join(self._block_lines).strip())
                self._block_lines.clear()

        return completed

    def flush(self) -> str | None:
        """Return any remaining unemitted Markdown content."""
        if self._line_buf:
            self._block_lines.append(self._line_buf)
            self._line_buf = ""
        remaining = "\n".join(self._block_lines).strip()
        self._block_lines.clear()
        return remaining or None


def _render_markdown(text: str) -> Markdown:
    """Render Markdown with Rich's native Markdown renderer."""
    return Markdown(text)


def _cli_approval_handler(action: str, detail: str) -> bool:
    """Interactive Human-in-the-Loop confirmation prompt for mutating/dangerous commands."""
    is_dangerous = "DANGEROUS" in action.upper()
    border = "bold red" if is_dangerous else "yellow"
    title = f"⚠️  Approval Required: {action}"
    console.print()
    console.print(Panel(detail, title=title, border_style=border))
    return typer.confirm("Allow this action?", default=False)


async def _run_streaming_ask(
    prompt: str,
    resolved: ResolvedModel,
    deps: WorkspaceDeps | None = None,
    message_history: Sequence[ModelMessage] | None = None,
) -> StreamTurnResult:
    """Stream Markdown block-by-block with a single-line status indicator (zero redraw duplication)."""
    status = console.status(f"[cyan]Thinking with {resolved.spec.canonical}...[/cyan]")
    status.start()
    splitter = _MarkdownBlockSplitter()
    emitted_any = False

    active_deps = deps
    if active_deps is not None and active_deps.approval_handler is not None:
        raw_handler = active_deps.approval_handler

        def _paused_approval(action: str, detail: str) -> bool:
            status.stop()
            try:
                return raw_handler(action, detail)
            finally:
                status.start()

        active_deps = dataclasses.replace(active_deps, approval_handler=_paused_approval)

    def _emit_block(block: str) -> None:
        nonlocal emitted_any
        status.stop()
        if not emitted_any:
            console.print()
            emitted_any = True
        console.print(_render_markdown(block))
        status.update(f"[cyan]Streaming with {resolved.spec.canonical}...[/cyan]")
        status.start()

    def _on_delta(chunk: str) -> None:
        for block in splitter.feed(chunk):
            _emit_block(block)

    def _on_tool_call(tool_name: str, args_json: str) -> None:
        nonlocal emitted_any
        status.stop()
        if remaining := splitter.flush():
            if not emitted_any:
                console.print()
                emitted_any = True
            console.print(_render_markdown(remaining))
        if not emitted_any:
            console.print()
            emitted_any = True
        preview = args_json if len(args_json) <= 120 else args_json[:117] + "..."
        console.print(f"[dim]🔧 {tool_name}({preview})[/dim]")
        status.update(f"[cyan]Running {tool_name}...[/cyan]")
        status.start()

    def _on_tool_result(tool_name: str, result_text: str) -> None:
        if tool_name not in ("edit_file", "write_file"):
            return
        if "\n--- a/" not in result_text:
            return
        summary_line, diff_body = result_text.split("\n", 1)
        status.stop()
        console.print(
            Panel(
                Syntax(diff_body, "diff", background_color="default", word_wrap=True),
                title=f"[bold green]{summary_line}[/bold green]",
                border_style="green",
            )
        )
        status.update(f"[cyan]Streaming with {resolved.spec.canonical}...[/cyan]")
        status.start()

    mcp_toolsets = (
        build_mcp_toolsets(load_mcp_config(active_deps.workspace_root))
        if active_deps is not None
        else []
    )
    plugin_capabilities = (
        PluginManager(active_deps.workspace_root).active_capabilities()
        if active_deps is not None
        else []
    )

    try:
        turn = await ask_stream(
            prompt,
            model=resolved.model,
            deps=active_deps,
            message_history=message_history,
            extra_capabilities=plugin_capabilities,
            extra_toolsets=mcp_toolsets,
            on_delta=_on_delta,
            on_tool_call=_on_tool_call,
            on_tool_result=_on_tool_result,
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        status.stop()
        if remaining := splitter.flush():
            if not emitted_any:
                console.print()
            console.print(_render_markdown(remaining))
        raise
    finally:
        status.stop()

    if remaining := splitter.flush():
        if not emitted_any:
            console.print()
        console.print(_render_markdown(remaining))
    elif not emitted_any and turn.output:
        console.print()
        console.print(_render_markdown(turn.output))

    return turn


@app.command()
def status() -> None:
    """Show current build status and next learning milestone."""
    console.print(
        Panel.fit(
            f"[bold cyan]mini-pup[/bold cyan] v{__version__}\n"
            "Stage: [bold green]Day 21 — v1.0.0 Release Complete (All 21 Days Shipped!)[/bold green]\n"
            "Docs : https://contione.github.io/pydantic-agent-lab/",
            title="🐶 Pydantic Agent Lab",
            border_style="cyan",
        )
    )


@app.command()
def web(
    host: Annotated[str, typer.Option("--host", help="Bind host address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port.")] = 8765,
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Model spec (`provider:model_id`) or alias."),
    ] = None,
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace root directory (defaults to CWD)."),
    ] = None,
    permission: Annotated[
        str,
        typer.Option("--permission", "-p", help="Permission mode: read-only, ask, or full."),
    ] = "read-only",
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Optional path to a TOML config file."),
    ] = None,
) -> None:
    """Launch the minimal local Starlette/SSE Web UI for mini-pup."""
    import uvicorn

    load_dotenv()
    if permission not in ("read-only", "ask", "full"):
        console.print(
            f"[bold red]Config Error:[/bold red] Invalid permission mode '{permission}'. "
            "Choose from: read-only, ask, full."
        )
        raise typer.Exit(code=1)

    try:
        resolved = resolve_model(model_spec=model, config_path=config)
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    perm_mode: PermissionMode = permission  # type: ignore[assignment]
    asgi_app = create_web_app(
        resolved=resolved,
        workspace_root=workspace or Path.cwd(),
        permission_mode=perm_mode,
    )
    console.print(
        f"[bold cyan]mini-pup Web UI[/bold cyan] running at http://{host}:{port} "
        f"[dim](model={resolved.spec.canonical}, mode={perm_mode})[/dim]"
    )
    uvicorn.run(asgi_app, host=host, port=port)


@app.command(name="eval")
def run_eval(
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Model spec to evaluate (defaults to config default)."),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Optional path to a TOML config file."),
    ] = None,
    out: Annotated[
        Path | None,
        typer.Option("--out", "-o", help="Optional JSON path to write the full EvalReport."),
    ] = None,
) -> None:
    """Run the 5-task automated coding eval suite and report Pass@1, latency, and cost."""
    load_dotenv()
    try:
        resolved = resolve_model(model_spec=model, config_path=config)
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    tasks = builtin_eval_tasks()
    console.print(
        f"[cyan]Running {len(tasks)} coding eval tasks with {resolved.spec.canonical}...[/cyan]"
    )
    report = asyncio.run(
        run_eval_suite(tasks, model_spec=resolved.spec.canonical, model=resolved.model)
    )

    table = Table(title=f"Eval Report — {report.model_spec}", header_style="bold cyan")
    table.add_column("Task ID", style="bold")
    table.add_column("Category")
    table.add_column("Result")
    table.add_column("Time", justify="right")
    table.add_column("Tokens", justify="right")
    table.add_column("Cost", justify="right")
    table.add_column("Detail")

    for r in report.results:
        badge = "[bold green]PASS[/bold green]" if r.passed else "[bold red]FAIL[/bold red]"
        table.add_row(
            r.task_id,
            r.category,
            badge,
            f"{r.elapsed_seconds:.2f}s",
            f"{r.total_tokens:,}",
            f"${r.cost_usd:.6f}",
            r.detail[:60],
        )

    console.print()
    console.print(table)
    console.print(
        f"\n[bold]Pass@1:[/bold] {report.passed_count}/{report.total_count} "
        f"([bold cyan]{report.pass_rate:.1f}%[/bold cyan]) | "
        f"[bold]Avg Latency:[/bold] {report.avg_latency_seconds:.2f}s | "
        f"[bold]Total Tokens:[/bold] {report.total_tokens:,} | "
        f"[bold]Total Cost:[/bold] ${report.total_cost_usd:.6f}"
    )

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"[dim]Saved JSON report to {out}[/dim]")


@app.command()
def plugins(
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace root directory (defaults to CWD)."),
    ] = None,
    enable: Annotated[
        str | None,
        typer.Option("--enable", help="Enable a plugin by name."),
    ] = None,
    disable: Annotated[
        str | None,
        typer.Option("--disable", help="Disable a plugin by name."),
    ] = None,
) -> None:
    """List or toggle dynamically discovered mini-pup plugins."""
    manager = PluginManager(workspace or Path.cwd())
    if enable:
        manager.set_enabled(enable, enabled=True)
        console.print(f"[green]Enabled plugin[/green] [cyan]{enable}[/cyan].")
    if disable:
        manager.set_enabled(disable, enabled=False)
        console.print(f"[yellow]Disabled plugin[/yellow] [cyan]{disable}[/cyan].")
    render_plugins_table(manager.discover(), console)


@app.command()
def mcp(
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace root directory (defaults to CWD)."),
    ] = None,
) -> None:
    """List MCP servers discovered from `mcp_servers.json`."""
    loaded = load_mcp_config(workspace or Path.cwd())
    render_mcp_table(loaded, console)


@app.command()
def models(
    config: Annotated[
        Path | None,
        typer.Option(
            "--config",
            "-c",
            help="Optional path to a TOML config file (defaults to ~/.mini_pup/config.toml & ./mini-pup.toml).",
        ),
    ] = None,
) -> None:
    """Show active default model, custom provider overrides, and configured aliases."""
    load_dotenv()
    try:
        cfg = load_config(config_path=config)
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    console.print(f"[bold]Default model:[/bold] [cyan]{cfg.default_model}[/cyan]")
    console.print(
        "[dim]All pydantic-ai built-in providers (deepseek, anthropic, openai, moonshotai, "
        "google, openrouter, ollama, ...) work out of the box via `<provider>:<model_id>`.[/dim]"
    )

    if cfg.providers:
        table = Table(title="Custom Providers / Overrides", header_style="bold cyan")
        table.add_column("Provider", style="bold")
        table.add_column("Type")
        table.add_column("Base URL")
        table.add_column("API Key Env")
        table.add_column("Key Status")

        for name, prov in sorted(cfg.providers.items()):
            kind_label = (
                "built-in override"
                if is_builtin_provider(name) and prov.mode != "openai-compatible"
                else "openai-compatible"
            )
            if prov.api_key_env:
                status_text = (
                    "[green]configured[/green]"
                    if has_secret(prov.api_key_env)
                    else "[yellow]missing[/yellow]"
                )
            else:
                status_text = "[dim]provider default[/dim]"

            table.add_row(
                name,
                kind_label,
                prov.base_url or "<provider default>",
                prov.api_key_env or "<provider default>",
                status_text,
            )
        console.print()
        console.print(table)
    else:
        console.print("\n[dim]No custom providers configured (add them in mini-pup.toml).[/dim]")

    if cfg.aliases:
        alias_table = Table(title="Model Aliases", header_style="bold magenta")
        alias_table.add_column("Alias", style="bold")
        alias_table.add_column("Target")
        for alias, target in sorted(cfg.aliases.items()):
            alias_table.add_row(alias, target)
        console.print()
        console.print(alias_table)


@app.command()
def ask(
    prompt: Annotated[str, typer.Argument(help="Prompt to send to the model.")],
    model: Annotated[
        str | None,
        typer.Option(
            "--model",
            "-m",
            help="Model spec (`provider:model_id`) or configured alias.",
        ),
    ] = None,
    base_url: Annotated[
        str | None,
        typer.Option("--base-url", help="Override provider API base URL."),
    ] = None,
    api_key_env: Annotated[
        str | None,
        typer.Option("--api-key-env", help="Override environment variable name storing the API key."),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Optional path to a TOML config file."),
    ] = None,
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace root directory (defaults to CWD)."),
    ] = None,
    worktree: Annotated[
        bool,
        typer.Option("--worktree", help="Run inside an isolated temporary Git worktree sandbox."),
    ] = False,
    keep_worktree: Annotated[
        bool,
        typer.Option("--keep-worktree", help="Keep the isolated worktree and branch after exit."),
    ] = False,
    permission: Annotated[
        str,
        typer.Option(
            "--permission",
            "-p",
            help="Workspace permission mode: read-only, ask, or full.",
        ),
    ] = "ask",
    stream: Annotated[
        bool,
        typer.Option("--stream/--no-stream", help="Enable or disable real-time streaming output."),
    ] = True,
    trace_enabled: Annotated[
        bool,
        typer.Option("--trace", help="Enable OpenTelemetry tracing and print the span tree."),
    ] = False,
) -> None:
    """Send a single prompt and render the response with token usage and latency."""
    load_dotenv()
    if permission not in ("read-only", "ask", "full"):
        console.print(
            f"[bold red]Config Error:[/bold red] Invalid permission mode '{permission}'. "
            "Choose from: read-only, ask, full."
        )
        raise typer.Exit(code=1)

    try:
        cfg = load_config(config_path=config)
        resolved = resolve_model(
            model_spec=model,
            base_url=base_url,
            api_key_env=api_key_env,
            config_path=config,
        )
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    wt_session: WorktreeSession | None = None
    active_root = workspace or Path.cwd()
    if worktree:
        try:
            wt_session = create_worktree(active_root)
        except (ValueError, RuntimeError) as exc:
            console.print(f"[bold red]Worktree Error:[/bold red] {exc}")
            raise typer.Exit(code=1) from None
        active_root = wt_session.worktree_path
        console.print(
            f"[cyan]Isolated worktree:[/cyan] {wt_session.worktree_path} "
            f"[dim](branch {wt_session.branch_name})[/dim]"
        )

    perm_mode: PermissionMode = permission  # type: ignore[assignment]
    deps = WorkspaceDeps(
        workspace_root=active_root,
        permission_mode=perm_mode,
        config=cfg,
        approval_handler=_cli_approval_handler,
    )

    telemetry: TelemetryHandle | None = configure_telemetry() if trace_enabled else None

    try:
        if stream:
            turn = asyncio.run(_run_streaming_ask(prompt, resolved, deps=deps))
            console.print()
            console.print(
                _format_usage_footer(
                    model_name=resolved.spec.canonical,
                    elapsed=turn.elapsed_seconds,
                    ttft=turn.ttft_seconds,
                    usage=turn.usage,
                )
            )
        else:
            start = time.perf_counter()
            with console.status(f"[cyan]Thinking with {resolved.spec.canonical}...[/cyan]"):
                result = ask_once(prompt, model=resolved.model, deps=deps)
            elapsed = time.perf_counter() - start
            console.print()
            console.print(_render_markdown(result.output))
            console.print()
            console.print(
                _format_usage_footer(
                    model_name=resolved.spec.canonical,
                    elapsed=elapsed,
                    usage=result.usage,
                )
            )
    except (KeyboardInterrupt, asyncio.CancelledError):
        console.print("\n[yellow]Interrupted by user.[/yellow]")
        raise typer.Exit(code=130) from None
    finally:
        if telemetry is not None:
            tree = format_trace_tree(telemetry.get_spans())
            telemetry.shutdown()
            console.print()
            console.print(Panel(tree, title="OpenTelemetry Trace Tree", border_style="magenta"))
        if wt_session is not None:
            summary = worktree_status_summary(wt_session)
            console.print(
                Panel(
                    summary,
                    title=f"Worktree Summary ({wt_session.branch_name})",
                    border_style="cyan",
                )
            )
            if keep_worktree:
                console.print(
                    f"[green]Kept worktree:[/green] {wt_session.worktree_path} "
                    f"(branch `{wt_session.branch_name}`)"
                )
            else:
                remove_worktree(wt_session, delete_branch=True)
                console.print("[dim]Cleaned up isolated worktree (main repo untouched).[/dim]")


@app.command()
def classify(
    prompt: Annotated[str, typer.Argument(help="Coding request to classify.")],
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Model spec (`provider:model_id`) or alias."),
    ] = None,
    permission: Annotated[
        str,
        typer.Option(
            "--permission",
            "-p",
            help="Workspace permission mode: read-only, ask, or full.",
        ),
    ] = "ask",
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace root directory (defaults to CWD)."),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Optional path to a TOML config file."),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the validated CodeIntent as raw JSON."),
    ] = False,
) -> None:
    """Classify a coding request into a strongly-typed CodeIntent using WorkspaceDeps."""
    load_dotenv()
    if permission not in ("read-only", "ask", "full"):
        console.print(
            f"[bold red]Config Error:[/bold red] Invalid permission mode '{permission}'. "
            "Choose from: read-only, ask, full."
        )
        raise typer.Exit(code=1)

    try:
        cfg = load_config(config_path=config)
        resolved = resolve_model(model_spec=model, config_path=config)
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    perm_mode: PermissionMode = permission  # type: ignore[assignment]
    deps = WorkspaceDeps(
        workspace_root=workspace or Path.cwd(),
        permission_mode=perm_mode,
        config=cfg,
        approval_handler=_cli_approval_handler,
    )

    start = time.perf_counter()
    with console.status(f"[cyan]Classifying intent with {resolved.spec.canonical}...[/cyan]"):
        result = classify_intent(prompt, model=resolved.model, deps=deps)
    elapsed = time.perf_counter() - start
    intent = result.output

    if as_json:
        console.print(intent.model_dump_json(indent=2), markup=False, highlight=False)
        return

    table = Table(title="Code Intent Classification", header_style="bold cyan", show_header=False)
    table.add_column("Field", style="bold")
    table.add_column("Value")
    table.add_row("Category", f"[cyan]{intent.category}[/cyan]")
    table.add_row("Summary", intent.summary)
    table.add_row("Requires Write", "yes" if intent.requires_write else "no")
    table.add_row("Risk Level", intent.risk_level)
    table.add_row("Confidence", f"{intent.confidence:.0%}")
    table.add_row("Permission Mode", deps.permission_mode)
    table.add_row(
        "Blocked",
        "[bold red]yes (read-only)[/bold red]" if intent.blocked_by_permission else "[green]no[/green]",
    )
    if intent.suggested_steps:
        steps_text = "\n".join(f"{i}. {step}" for i, step in enumerate(intent.suggested_steps, 1))
        table.add_row("Suggested Steps", steps_text)

    console.print()
    console.print(table)
    console.print()
    console.print(
        _format_usage_footer(
            model_name=resolved.spec.canonical,
            elapsed=elapsed,
            usage=result.usage,
        )
    )


@app.command()
def sessions(
    limit: Annotated[
        int,
        typer.Option("--limit", "-n", help="Maximum number of recent sessions to display."),
    ] = 20,
    db: Annotated[
        Path | None,
        typer.Option("--db", help="Optional SQLite database path (defaults to ~/.mini_pup/config.db)."),
    ] = None,
) -> None:
    """List recent saved chat sessions from SQLite."""
    store = SessionStore(db_path=db)
    render_sessions_table(store.list_sessions(limit=limit), console)


@app.command()
def chat(
    model: Annotated[
        str | None,
        typer.Option("--model", "-m", help="Initial model spec (`provider:model_id`) or alias."),
    ] = None,
    base_url: Annotated[
        str | None,
        typer.Option("--base-url", help="Override initial provider API base URL."),
    ] = None,
    api_key_env: Annotated[
        str | None,
        typer.Option("--api-key-env", help="Override environment variable name storing the API key."),
    ] = None,
    permission: Annotated[
        str,
        typer.Option(
            "--permission",
            "-p",
            help="Workspace permission mode: read-only, ask, or full.",
        ),
    ] = "ask",
    workspace: Annotated[
        Path | None,
        typer.Option("--workspace", "-w", help="Workspace root directory (defaults to CWD)."),
    ] = None,
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Optional path to a TOML config file."),
    ] = None,
    resume: Annotated[
        str | None,
        typer.Option("--resume", "-r", help="Resume a saved session by full ID or prefix."),
    ] = None,
    db: Annotated[
        Path | None,
        typer.Option("--db", help="Optional SQLite database path (defaults to ~/.mini_pup/config.db)."),
    ] = None,
    ui: Annotated[
        str,
        typer.Option(
            "--ui",
            help="Terminal UI mode: auto (Pax TUI in TTY, classic in pipes), pax, or classic.",
        ),
    ] = "auto",
) -> None:
    """Start an interactive multi-turn chat powered by Pydantic AI Pax TUI (or classic REPL)."""
    load_dotenv()
    if permission not in ("read-only", "ask", "full"):
        console.print(
            f"[bold red]Config Error:[/bold red] Invalid permission mode '{permission}'. "
            "Choose from: read-only, ask, full."
        )
        raise typer.Exit(code=1)

    if ui not in ("auto", "pax", "classic"):
        console.print(
            f"[bold red]Config Error:[/bold red] Invalid UI mode '{ui}'. "
            "Choose from: auto, pax, classic."
        )
        raise typer.Exit(code=1)

    use_pax = ui == "pax" or (
        ui == "auto" and db is None and sys.stdin.isatty() and sys.stdout.isatty()
    )
    if use_pax:
        perm_mode_pax: PermissionMode = permission  # type: ignore[assignment]
        try:
            agent, deps = build_pax_agent(
                model_spec=model,
                base_url=base_url,
                api_key_env=api_key_env,
                workspace=workspace,
                permission=perm_mode_pax,
                config_path=config,
                approval_handler=_cli_approval_handler,
            )
        except (FileNotFoundError, TypeError, ValueError) as exc:
            console.print(f"[bold red]Config Error:[/bold red] {exc}")
            raise typer.Exit(code=1) from None

        try:
            launch_pax_tui(agent, deps=deps, resume=resume, console=console)
        except KeyboardInterrupt:
            raise typer.Exit(code=130) from None
        return

    try:
        cfg = load_config(config_path=config)
        factory = ModelFactory(cfg)
        resolved = resolve_model(
            model_spec=model,
            base_url=base_url,
            api_key_env=api_key_env,
            config_path=config,
        )
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    perm_mode: PermissionMode = permission  # type: ignore[assignment]
    deps = WorkspaceDeps(
        workspace_root=workspace or Path.cwd(),
        permission_mode=perm_mode,
        config=cfg,
        approval_handler=_cli_approval_handler,
    )
    store = SessionStore(db_path=db)
    session = ChatSession(resolved=resolved, deps=deps, factory=factory, store=store)

    if resume is not None:
        try:
            stored = store.load_session(resume)
        except ValueError as exc:
            console.print(f"[bold red]Resume Error:[/bold red] {exc}")
            raise typer.Exit(code=1) from None
        if stored is None:
            console.print(f"[bold red]Resume Error:[/bold red] Session '{resume}' not found.")
            raise typer.Exit(code=1)
        if warn := session.load_stored(stored):
            console.print(f"[yellow]Note:[/yellow] {warn}")

    run_chat_repl(
        session=session,
        console=console,
        run_turn=_run_streaming_ask,
        format_footer=lambda model_name, elapsed, usage, ttft: _format_usage_footer(
            model_name=model_name,
            elapsed=elapsed,
            usage=usage,
            ttft=ttft,
        ),
    )


if __name__ == "__main__":
    app()
