"""Day 20: OpenTelemetry observability via `Agent.instrument_all()` and Trace Tree renderer."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent, InstrumentationSettings


@dataclass
class TelemetryHandle:
    """Active OpenTelemetry tracer provider and optional in-memory span buffer."""

    provider: TracerProvider
    memory_exporter: InMemorySpanExporter | None = None

    def get_spans(self) -> tuple[ReadableSpan, ...]:
        if self.memory_exporter is None:
            return ()
        return self.memory_exporter.get_finished_spans()

    def clear(self) -> None:
        if self.memory_exporter is not None:
            self.memory_exporter.clear()

    def shutdown(self) -> None:
        Agent.instrument_all(False)
        self.provider.shutdown()


def configure_telemetry(
    *,
    service_name: str = "mini-pup",
    console_export: bool = False,
    in_memory: bool = True,
) -> TelemetryHandle:
    """Enable `pydantic-ai` OpenTelemetry instrumentation with a local TracerProvider."""
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    memory_exporter: InMemorySpanExporter | None = None

    if in_memory:
        memory_exporter = InMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(memory_exporter))
    if console_export:
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))

    trace.set_tracer_provider(provider)
    Agent.instrument_all(InstrumentationSettings(tracer_provider=provider))
    return TelemetryHandle(provider=provider, memory_exporter=memory_exporter)


def _span_duration_ms(span: ReadableSpan) -> float:
    if span.start_time is None or span.end_time is None:
        return 0.0
    return (span.end_time - span.start_time) / 1_000_000.0


def format_trace_tree(spans: Sequence[ReadableSpan]) -> str:
    """Format OpenTelemetry spans into a readable parent-child ASCII trace tree."""
    if not spans:
        return "(no spans recorded)"

    by_id: dict[int, ReadableSpan] = {}
    children: dict[int | None, list[ReadableSpan]] = {}

    for span in spans:
        ctx = span.get_span_context()
        if ctx is None:
            continue
        by_id[ctx.span_id] = span

    for span in spans:
        parent_id = span.parent.span_id if span.parent is not None else None
        key = parent_id if parent_id in by_id else None
        children.setdefault(key, []).append(span)

    for group in children.values():
        group.sort(key=lambda s: s.start_time or 0)

    lines: list[str] = []

    def _walk(parent_key: int | None, depth: int) -> None:
        for span in children.get(parent_key, []):
            indent = "  " * depth + ("└─ " if depth > 0 else "")
            dur = _span_duration_ms(span)
            attrs = span.attributes or {}
            extras: list[str] = []
            for attr_key in (
                "gen_ai.request.model",
                "gen_ai.tool.name",
                "gen_ai.usage.input_tokens",
                "gen_ai.usage.output_tokens",
            ):
                if attr_key in attrs:
                    short = attr_key.split(".")[-1]
                    extras.append(f"{short}={attrs[attr_key]}")
            extra_str = f" [{', '.join(extras)}]" if extras else ""
            lines.append(f"{indent}{span.name} ({dur:.1f}ms){extra_str}")
            ctx = span.get_span_context()
            if ctx is not None:
                _walk(ctx.span_id, depth + 1)

    _walk(None, 0)
    return "\n".join(lines)
