"""CLI entrypoint for mini-pup (evolves day by day over 21 days)."""

from __future__ import annotations

import time

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from agent_lab import __version__
from agent_lab.agent import (
    DEFAULT_API_KEY_ENV,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    ask_once,
    build_openai_compatible_model,
)

app = typer.Typer(
    name="mini-pup",
    help="A 21-day hands-on mini Coding Agent built on pydantic-ai.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def status() -> None:
    """Show current build status and next learning milestone."""
    console.print(
        Panel.fit(
            f"[bold cyan]mini-pup[/bold cyan] v{__version__}\n"
            "Stage: [bold green]Day 1 — Minimal pydantic-ai Agent (`mini-pup ask`)[/bold green]\n"
            "Next : [yellow]Day 2 — Multi-provider Model Factory & Secrets[/yellow]\n"
            "Plan : https://contione.github.io/pydantic-agent-lab/",
            title="🐶 Pydantic Agent Lab",
            border_style="cyan",
        )
    )


@app.command()
def ask(
    prompt: str = typer.Argument(..., help="Prompt to send to the model."),
    model: str = typer.Option(
        DEFAULT_MODEL,
        "--model",
        "-m",
        help="Model ID served by the endpoint.",
    ),
    base_url: str = typer.Option(
        DEFAULT_BASE_URL,
        "--base-url",
        help="OpenAI-compatible API base URL.",
    ),
    api_key_env: str = typer.Option(
        DEFAULT_API_KEY_ENV,
        "--api-key-env",
        help="Environment variable name storing the API key.",
    ),
) -> None:
    """Send a single prompt and display the response plus token usage."""
    load_dotenv()
    try:
        chat_model = build_openai_compatible_model(
            model_name=model,
            base_url=base_url,
            api_key_env=api_key_env,
        )
    except ValueError as exc:
        console.print(f"[bold red]Config Error:[/bold red] {exc}")
        raise typer.Exit(code=1) from None

    start = time.perf_counter()
    with console.status(f"[cyan]Thinking with {model}...[/cyan]"):
        result = ask_once(prompt, model=chat_model)
    elapsed = time.perf_counter() - start

    console.print()
    console.print(Markdown(result.output))
    usage = result.usage
    console.print()
    console.print(
        f"[dim]model={model} | time={elapsed:.2f}s | requests={usage.requests} | "
        f"in={usage.input_tokens} | out={usage.output_tokens} | total={usage.total_tokens}[/dim]"
    )


if __name__ == "__main__":
    app()
