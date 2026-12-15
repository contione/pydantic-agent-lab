"""CLI entrypoint for mini-pup (evolves day by day over 21 days)."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Annotated, ClassVar

import typer
from dotenv import load_dotenv
from pydantic_ai.usage import RunUsage
from rich.console import Console, ConsoleOptions, RenderResult
from rich.markdown import CodeBlock, Heading, Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from agent_lab import __version__
from agent_lab.agent import StreamTurnResult, ask_once, ask_stream
from agent_lab.config import has_secret, load_config
from agent_lab.model_factory import ModelFactory, ResolvedModel, is_builtin_provider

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


class _CleanCodeBlock(CodeBlock):
    """CodeBlock without full-width background fill (clean syntax highlight & copy-paste)."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        code = str(self.text).rstrip()
        if self.lexer_name:
            yield Text(f"```{self.lexer_name}", style="dim")
        yield Syntax(
            code,
            self.lexer_name or "text",
            theme=self.theme,
            background_color="default",
            word_wrap=True,
        )
        yield Text("```", style="dim")


class _LeftHeading(Heading):
    """Left-aligned Markdown heading (avoids Rich's centered H1)."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        level = int(self.tag[1:])
        yield Text(f"{'#' * level} {self.text.plain}", style="bold cyan")


class _CleanMarkdown(Markdown):
    """Markdown renderer with left-aligned headings and copy-friendly code blocks."""

    elements: ClassVar[dict[str, type]] = {
        **Markdown.elements,
        "fence": _CleanCodeBlock,
        "heading_open": _LeftHeading,
    }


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
    """Render Markdown with syntax highlighting and terminal-safe blocks."""
    return _CleanMarkdown(text)


async def _run_streaming_ask(prompt: str, resolved: ResolvedModel) -> StreamTurnResult:
    """Stream Markdown block-by-block with a single-line status indicator (zero redraw duplication)."""
    status = console.status(f"[cyan]Thinking with {resolved.spec.canonical}...[/cyan]")
    status.start()
    splitter = _MarkdownBlockSplitter()
    emitted_any = False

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

    try:
        turn = await ask_stream(
            prompt,
            model=resolved.model,
            on_delta=_on_delta,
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
            "Stage: [bold green]Day 3 — Streaming Output & Rich Rendering[/bold green]\n"
            "Next : [yellow]Day 4 — Structured Output & RunContext (Deps)[/yellow]\n"
            "Plan : https://contione.github.io/pydantic-agent-lab/",
            title="🐶 Pydantic Agent Lab",
            border_style="cyan",
        )
    )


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
    stream: Annotated[
        bool,
        typer.Option("--stream/--no-stream", help="Enable or disable real-time streaming output."),
    ] = True,
) -> None:
    """Send a single prompt and render the response with token usage and latency."""
    load_dotenv()
    try:
        resolved = resolve_model(
            model_spec=model,
            base_url=base_url,
            api_key_env=api_key_env,
            config_path=config,
        )
    except (FileNotFoundError, TypeError, ValueError) as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    try:
        if stream:
            turn = asyncio.run(_run_streaming_ask(prompt, resolved))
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
                result = ask_once(prompt, model=resolved.model)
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


if __name__ == "__main__":
    app()
