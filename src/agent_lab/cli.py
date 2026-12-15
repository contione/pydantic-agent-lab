"""CLI entrypoint for mini-pup (evolves day by day over 21 days)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from agent_lab import __version__
from agent_lab.agent import ask_once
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


@app.command()
def status() -> None:
    """Show current build status and next learning milestone."""
    console.print(
        Panel.fit(
            f"[bold cyan]mini-pup[/bold cyan] v{__version__}\n"
            "Stage: [bold green]Day 2 — Multi-provider Model Factory & Secrets[/bold green]\n"
            "Next : [yellow]Day 3 — Streaming Output & Rich Rendering[/yellow]\n"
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
) -> None:
    """Send a single prompt and display the response plus token usage."""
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

    start = time.perf_counter()
    with console.status(f"[cyan]Thinking with {resolved.spec.canonical}...[/cyan]"):
        result = ask_once(prompt, model=resolved.model)
    elapsed = time.perf_counter() - start

    console.print()
    console.print(Markdown(result.output))
    usage = result.usage
    console.print()
    console.print(
        f"[dim]model={resolved.spec.canonical} | time={elapsed:.2f}s | requests={usage.requests} | "
        f"in={usage.input_tokens} | out={usage.output_tokens} | total={usage.total_tokens}[/dim]"
    )


if __name__ == "__main__":
    app()
