"""CLI entrypoint for mini-pup (evolves day by day over 21 days)."""

from __future__ import annotations

import typer
from rich.console import Console
from rich.panel import Panel

from agent_lab import __version__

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
            "Stage: [bold green]Day 0 — Project Initialized[/bold green]\n"
            "Next : [yellow]Day 1 — Wire up first pydantic-ai Agent (`mini-pup ask`)[/yellow]\n"
            "Plan : https://contione.github.io/pydantic-agent-lab/",
            title="🐶 Pydantic Agent Lab",
            border_style="cyan",
        )
    )


if __name__ == "__main__":
    app()
