"""Day 10: Context window monitor (`infer_model_profile` + `tiktoken`) and history compaction."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import tiktoken
from pydantic_ai import Agent, ModelMessage, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models import Model, infer_model_profile

DEFAULT_CONTEXT_WINDOW = 128_000
DEFAULT_COMPACT_THRESHOLD = 0.80
DEFAULT_KEEP_RECENT_MESSAGES = 2

_COMPACTION_INSTRUCTIONS = (
    "You are a conversation compactor for Contione, a coding agent. "
    "Summarize the earlier conversation history into a concise, high-signal working memory "
    "so the coding session can continue without losing critical context. "
    "Preserve: (1) user goals & explicit constraints/secrets, (2) files inspected or modified, "
    "(3) key technical decisions and findings, (4) pending next steps. "
    "Be brief and factual; use bullet points."
)

_ENCODER: tiktoken.Encoding | None = None


def _get_encoder() -> tiktoken.Encoding | None:
    global _ENCODER
    if _ENCODER is None:
        try:
            _ENCODER = tiktoken.get_encoding("cl100k_base")
        except Exception:  # noqa: BLE001
            return None
    return _ENCODER


def get_context_window(model_id: str) -> int:
    """Resolve context window size from `pydantic-ai`'s model profile registry."""
    profile = infer_model_profile(model_id)
    window = profile.get("context_window")
    if isinstance(window, int) and window > 0:
        return window
    return DEFAULT_CONTEXT_WINDOW


def _extract_message_text(msg: ModelMessage) -> str:
    chunks: list[str] = []
    for part in msg.parts:
        content = getattr(part, "content", None)
        if isinstance(content, str):
            chunks.append(content)
        elif content is not None:
            chunks.append(str(content))
        args = getattr(part, "args", None)
        if args is not None:
            chunks.append(str(args))
    return "\n".join(chunks)


def estimate_tokens(text: str) -> int:
    """Estimate token count using tiktoken `cl100k_base` (falls back to chars/4)."""
    if not text:
        return 0
    enc = _get_encoder()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    return max(1, len(text) // 4)


def estimate_messages_tokens(messages: Sequence[ModelMessage]) -> int:
    """Estimate total tokens across a sequence of `ModelMessage` objects."""
    total = 0
    for msg in messages:
        # ~4 tokens per message framing overhead + content tokens
        total += 4 + estimate_tokens(_extract_message_text(msg))
    return total


@dataclass(frozen=True, slots=True)
class ContextBudget:
    """Snapshot of current context window utilization."""

    used_tokens: int
    context_window: int
    threshold: float = DEFAULT_COMPACT_THRESHOLD

    @property
    def ratio(self) -> float:
        if self.context_window <= 0:
            return 0.0
        return self.used_tokens / self.context_window

    @property
    def should_compact(self) -> bool:
        return self.ratio >= self.threshold

    def format_bar(self, width: int = 20) -> str:
        """Render a compact ASCII/Unicode progress bar for terminal display."""
        clamped = min(1.0, max(0.0, self.ratio))
        filled = round(clamped * width)
        bar = "█" * filled + "░" * (width - filled)
        pct = clamped * 100
        return f"[{bar}] {pct:5.1f}% ({self.used_tokens:,} / {self.context_window:,} tokens)"


@dataclass(frozen=True, slots=True)
class CompactionOutcome:
    """Result of compacting conversation history."""

    before_tokens: int
    after_tokens: int
    before_messages: int
    after_messages: int
    summary: str
    messages: list[ModelMessage]

    @property
    def saved_tokens(self) -> int:
        return max(0, self.before_tokens - self.after_tokens)


def compute_context_budget(
    messages: Sequence[ModelMessage],
    *,
    model_id: str,
    threshold: float = DEFAULT_COMPACT_THRESHOLD,
    context_window_override: int | None = None,
) -> ContextBudget:
    """Compute current context window budget for a message history."""
    window = context_window_override or get_context_window(model_id)
    used = estimate_messages_tokens(messages)
    return ContextBudget(used_tokens=used, context_window=window, threshold=threshold)


def _format_transcript(messages: Sequence[ModelMessage]) -> str:
    lines: list[str] = []
    for idx, msg in enumerate(messages, start=1):
        role = "USER" if isinstance(msg, ModelRequest) else "ASSISTANT"
        body = _extract_message_text(msg).strip()
        if body:
            lines.append(f"[{idx}] {role}:\n{body}")
    return "\n\n".join(lines)


def _is_turn_start(message: ModelMessage) -> bool:
    """Return True if `message` is a clean user-turn start (no orphaned tool returns)."""
    if not isinstance(message, ModelRequest):
        return False
    has_user = any(isinstance(p, UserPromptPart) for p in message.parts)
    has_tool_return = any(isinstance(p, ToolReturnPart) for p in message.parts)
    return has_user and not has_tool_return


def _find_safe_split_index(messages: list[ModelMessage], target: int) -> int:
    """Align `target` to a clean turn boundary so `ToolCallPart`/`ToolReturnPart` stay paired."""
    if target >= len(messages):
        return len(messages)
    for idx in range(target, 0, -1):
        if _is_turn_start(messages[idx]):
            return idx
    for idx in range(target + 1, len(messages)):
        if _is_turn_start(messages[idx]):
            return idx
    return 0


async def compact_messages(
    messages: Sequence[ModelMessage],
    *,
    model: Model | str,
    focus: str | None = None,
    keep_recent: int = DEFAULT_KEEP_RECENT_MESSAGES,
) -> CompactionOutcome:
    """Summarize older messages while keeping the most recent messages verbatim."""
    before_list = list(messages)
    before_tokens = estimate_messages_tokens(before_list)

    if len(before_list) <= keep_recent:
        return CompactionOutcome(
            before_tokens=before_tokens,
            after_tokens=before_tokens,
            before_messages=len(before_list),
            after_messages=len(before_list),
            summary="",
            messages=before_list,
        )

    raw_split = len(before_list) - keep_recent if keep_recent > 0 else len(before_list)
    split_at = _find_safe_split_index(before_list, raw_split) if keep_recent > 0 else len(before_list)
    if split_at <= 0:
        return CompactionOutcome(
            before_tokens=before_tokens,
            after_tokens=before_tokens,
            before_messages=len(before_list),
            after_messages=len(before_list),
            summary="",
            messages=before_list,
        )
    older = before_list[:split_at]
    recent = before_list[split_at:]

    transcript = _format_transcript(older)
    prompt = f"Summarize the following earlier conversation turns:\n\n{transcript}"
    if focus and focus.strip():
        prompt += f"\n\nSpecial focus requested by user: {focus.strip()}"

    compactor: Agent[None, str] = Agent(
        model=model,
        instructions=_COMPACTION_INSTRUCTIONS,
    )
    result = await compactor.run(prompt)
    summary_text = result.output.strip()

    summary_msg = ModelRequest(
        parts=[
            UserPromptPart(
                content=(
                    "[Compacted conversation summary — earlier turns condensed to save context]\n"
                    f"{summary_text}"
                )
            )
        ]
    )
    compacted_history: list[ModelMessage] = [summary_msg, *recent]
    after_tokens = estimate_messages_tokens(compacted_history)

    return CompactionOutcome(
        before_tokens=before_tokens,
        after_tokens=after_tokens,
        before_messages=len(before_list),
        after_messages=len(compacted_history),
        summary=summary_text,
        messages=compacted_history,
    )
