---
name: code-review
description: Structured code review checklist covering correctness, type safety, security boundaries, and maintainability. Load when asked to review code or audit a module.
---

# Code Review Skill

When performing a code review, follow this structured checklist:

1. **Read the actual code first**: Use `read_file` or `grep_search` before commenting.
2. **Correctness & Edge Cases**: Check null/empty handling, off-by-one errors, exception paths, and concurrency/async safety.
3. **Security & Boundaries**: Check path traversal, secret exposure (`SecretStr`), command injection, and permission enforcement.
4. **Type Safety & Architecture**: Verify strict type annotations, Pydantic validation, and Single Source of Truth (no duplicate constants or dead wrappers).
5. **Output Format**:
   - **Verdict**: Approve / Approve with nits / Request changes
   - **Findings**: Bullet list ordered by severity (`[High]`, `[Medium]`, `[Low]`) with exact file + line references.
   - **Suggested Improvements**: Concrete, minimal code changes.
