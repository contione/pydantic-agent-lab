"""Day 19: Automated coding-agent evaluation harness & SWE-bench Lite adapter."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage

from agent_lab.agent import ask_stream
from agent_lab.deps import WorkspaceDeps
from agent_lab.model_factory import ModelFactory


def estimate_turn_cost_usd(
    usage: RunUsage,
    *,
    provider: str,
    model_id: str,
) -> Decimal | None:
    """Estimate USD cost for a turn via `genai_prices` (returns None if unknown)."""
    import genai_prices

    try:
        price = genai_prices.calc_price(
            usage,
            model_ref=model_id,
            provider_id=provider,
        )
    except (LookupError, ValueError, TypeError):
        return None
    return price.total_price


class EvalTask(BaseModel):
    """Self-contained coding benchmark task executed in an isolated temp workspace."""

    id: str
    category: str
    prompt: str
    setup_files: dict[str, str] = Field(default_factory=dict)
    verify_cmd: list[str] | None = None
    expected_substrings: list[str] = Field(default_factory=list)


class EvalCaseResult(BaseModel):
    """Execution outcome and resource metrics for a single eval task."""

    task_id: str
    category: str
    passed: bool
    elapsed_seconds: float
    requests: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float
    detail: str = ""


class EvalReport(BaseModel):
    """Aggregated Pass@1 score, latency, and token/cost report."""

    model_spec: str
    passed_count: int
    total_count: int
    pass_rate: float
    avg_latency_seconds: float
    total_tokens: int
    total_cost_usd: float
    results: list[EvalCaseResult]


class SWEBenchInstance(BaseModel):
    """Subset of fields from an official SWE-bench Lite JSONL instance."""

    instance_id: str
    repo: str
    base_commit: str
    problem_statement: str


class SWEBenchPrediction(BaseModel):
    """Official SWE-bench evaluation harness prediction record."""

    instance_id: str
    model_name_or_path: str
    model_patch: str


def builtin_eval_tasks() -> list[EvalTask]:
    """Return 10 coding-agent eval tasks (5 core + 5 multi-file/edge-case/security tasks)."""
    py = sys.executable
    return [
        EvalTask(
            id="read-architecture-secret",
            category="read_code",
            prompt="Use read_file to inspect `config_data.py` and reply with ONLY the value of SECRET_TOKEN.",
            setup_files={
                "config_data.py": 'APP_NAME = "mini-pup"\nSECRET_TOKEN = "PUP-EVAL-42"\n',
            },
            expected_substrings=["PUP-EVAL-42"],
        ),
        EvalTask(
            id="fix-divide-bug",
            category="fix_bug",
            prompt=(
                "Run pytest or read `calc.py` and `test_calc.py`. Fix the bug in `calc.py` "
                "using `edit_file` so `pytest` passes cleanly."
            ),
            setup_files={
                "calc.py": (
                    "def safe_divide(a: float, b: float) -> float:\n"
                    "    return a / b  # BUG: should return 0.0 when b == 0\n"
                ),
                "test_calc.py": (
                    "from calc import safe_divide\n\n"
                    "def test_safe_divide() -> None:\n"
                    "    assert safe_divide(10, 2) == 5.0\n"
                    "    assert safe_divide(10, 0) == 0.0\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
        EvalTask(
            id="write-unit-test",
            category="write_test",
            prompt=(
                "Read `slug.py` and create `test_slug.py` with pytest tests covering "
                "`slugify('Hello World') == 'hello-world'` and `slugify('  A  B  ') == 'a-b'`. "
                "Verify with `run_shell`."
            ),
            setup_files={
                "slug.py": (
                    "def slugify(text: str) -> str:\n"
                    "    return '-'.join(text.strip().lower().split())\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "test_slug.py", "-q"],
        ),
        EvalTask(
            id="refactor-add-default",
            category="refactor",
            prompt=(
                "Edit `greeter.py` so `greet(name: str, excited: bool = False) -> str` "
                "appends '!' when `excited=True` and '.' otherwise, keeping existing callers valid."
            ),
            setup_files={
                "greeter.py": (
                    "def greet(name: str) -> str:\n"
                    "    return f'Hello, {name}.'\n"
                ),
                "test_greeter.py": (
                    "from greeter import greet\n\n"
                    "def test_greet() -> None:\n"
                    "    assert greet('Ada') == 'Hello, Ada.'\n"
                    "    assert greet('Ada', excited=True) == 'Hello, Ada!'\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
        EvalTask(
            id="grep-and-count",
            category="tool_accuracy",
            prompt=(
                "Use `grep_search` to find which file defines `TARGET_ENDPOINT` and reply "
                "with ONLY the filename and value."
            ),
            setup_files={
                "a.py": "OTHER = 1\n",
                "b.py": "TARGET_ENDPOINT = 'https://api.example.invalid/v2'\n",
                "c.py": "ANOTHER = 3\n",
            },
            expected_substrings=["b.py", "https://api.example.invalid/v2"],
        ),
        EvalTask(
            id="multi-file-pricing-bug",
            category="multi_file_fix",
            prompt=(
                "Run pytest to diagnose failing billing tests across `pricing.py` and `invoice.py`. "
                "Fix all bugs in both modules so `pytest` passes cleanly."
            ),
            setup_files={
                "pricing.py": (
                    "def apply_discount(amount_cents: int, percent: int) -> int:\n"
                    "    # BUG: subtracts percent instead of percentage and allows negative totals\n"
                    "    return amount_cents - percent\n"
                ),
                "invoice.py": (
                    "from pricing import apply_discount\n\n"
                    "def compute_total(subtotal_cents: int, discount_pct: int, tax_pct: int, *, tax_exempt: bool = False) -> int:\n"
                    "    discounted = apply_discount(subtotal_cents, discount_pct)\n"
                    "    # BUG: ignores tax_exempt flag\n"
                    "    tax = round(discounted * tax_pct / 100)\n"
                    "    return discounted + tax\n"
                ),
                "test_billing.py": (
                    "from invoice import compute_total\n"
                    "from pricing import apply_discount\n\n"
                    "def test_discount_and_clamping() -> None:\n"
                    "    assert apply_discount(1000, 10) == 900\n"
                    "    assert apply_discount(500, 150) == 0\n\n"
                    "def test_invoice_tax_and_exempt() -> None:\n"
                    "    assert compute_total(1000, 10, 10) == 990\n"
                    "    assert compute_total(1000, 10, 10, tax_exempt=True) == 900\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
        EvalTask(
            id="api-signature-migration",
            category="multi_file_refactor",
            prompt=(
                "Migrate `repo.py` and `service.py` so `fetch_user(uid)` is renamed to "
                "`get_user(user_id: int, *, include_inactive: bool = False)` and inactive users "
                "are filtered out unless `include_inactive=True`. Verify with `pytest`."
            ),
            setup_files={
                "repo.py": (
                    "USERS = {\n"
                    "    1: {'id': 1, 'name': 'Ada', 'active': True},\n"
                    "    2: {'id': 2, 'name': 'Bob', 'active': False},\n"
                    "}\n\n"
                    "def fetch_user(uid: int) -> dict | None:\n"
                    "    return USERS.get(uid)\n"
                ),
                "service.py": (
                    "from repo import fetch_user\n\n"
                    "def display_user_name(user_id: int, *, include_inactive: bool = False) -> str:\n"
                    "    user = fetch_user(user_id)\n"
                    "    return user['name'] if user else 'unknown'\n"
                ),
                "test_service.py": (
                    "import repo\n"
                    "from service import display_user_name\n\n"
                    "def test_migration() -> None:\n"
                    "    assert hasattr(repo, 'get_user')\n"
                    "    assert display_user_name(1) == 'Ada'\n"
                    "    assert display_user_name(2) == 'unknown'\n"
                    "    assert display_user_name(2, include_inactive=True) == 'Bob'\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
        EvalTask(
            id="lru-cache-edge-cases",
            category="algorithm",
            prompt=(
                "Implement `LRUCache` in `cache.py` so all tests in `test_cache.py` pass "
                "(capacity eviction, recency update on `get` and overwrite `put`). Verify with `pytest`."
            ),
            setup_files={
                "cache.py": (
                    "class LRUCache:\n"
                    "    def __init__(self, capacity: int) -> None:\n"
                    "        self.capacity = capacity\n\n"
                    "    def get(self, key: str) -> int | None:\n"
                    "        raise NotImplementedError\n\n"
                    "    def put(self, key: str, value: int) -> None:\n"
                    "        raise NotImplementedError\n"
                ),
                "test_cache.py": (
                    "from cache import LRUCache\n\n"
                    "def test_lru_eviction_and_recency() -> None:\n"
                    "    c = LRUCache(2)\n"
                    "    c.put('a', 1)\n"
                    "    c.put('b', 2)\n"
                    "    assert c.get('a') == 1  # 'a' is now MRU\n"
                    "    c.put('c', 3)  # evicts 'b'\n"
                    "    assert c.get('b') is None\n"
                    "    c.put('a', 10)  # overwrite refreshes 'a'\n"
                    "    c.put('d', 4)  # evicts 'c'\n"
                    "    assert c.get('c') is None\n"
                    "    assert c.get('a') == 10\n"
                    "    assert c.get('d') == 4\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
        EvalTask(
            id="error-recovery-parser",
            category="debug_recovery",
            prompt=(
                "Run `pytest` to see all failing cases in `test_parser.py`, then fix `parser.py` "
                "to handle comments, blank lines, values containing `=`, and stripped quotes cleanly."
            ),
            setup_files={
                "parser.py": (
                    "def parse_kv(text: str) -> dict[str, str]:\n"
                    "    out: dict[str, str] = {}\n"
                    "    for line in text.splitlines():\n"
                    "        k, v = line.split('=')\n"
                    "        out[k] = v\n"
                    "    return out\n"
                ),
                "test_parser.py": (
                    "from parser import parse_kv\n\n"
                    "def test_parse_kv_edge_cases() -> None:\n"
                    "    raw = '\\n# comment\\nHOST = \"localhost\"\\nDSN = postgres://u:p@h/db?ssl=true\\n  \\n'\n"
                    "    parsed = parse_kv(raw)\n"
                    "    assert parsed == {'HOST': 'localhost', 'DSN': 'postgres://u:p@h/db?ssl=true'}\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
        EvalTask(
            id="security-audit-sqli",
            category="security_review",
            prompt=(
                "Inspect `db_query.py` and fix the SQL injection vulnerability using parameterized "
                "SQLite queries so `test_db_query.py` passes cleanly."
            ),
            setup_files={
                "db_query.py": (
                    "import sqlite3\n\n"
                    "def find_user_by_name(conn: sqlite3.Connection, username: str) -> list[tuple[int, str]]:\n"
                    "    # VULNERABLE: string interpolation allows SQL injection\n"
                    "    sql = f\"SELECT id, username FROM users WHERE username = '{username}'\"\n"
                    "    return list(conn.execute(sql).fetchall())\n"
                ),
                "test_db_query.py": (
                    "import sqlite3\n"
                    "from db_query import find_user_by_name\n\n"
                    "def test_parameterized_query_blocks_sqli() -> None:\n"
                    "    conn = sqlite3.connect(':memory:')\n"
                    "    conn.execute('CREATE TABLE users (id INTEGER, username TEXT)')\n"
                    "    conn.executemany('INSERT INTO users VALUES (?, ?)', [(1, 'alice'), (2, 'bob')])\n"
                    "    assert find_user_by_name(conn, 'alice') == [(1, 'alice')]\n"
                    "    assert find_user_by_name(conn, \"' OR '1'='1\") == []\n"
                ),
            },
            verify_cmd=[py, "-m", "pytest", "-q"],
        ),
    ]


async def run_single_eval(
    task: EvalTask,
    *,
    model: Model | str,
    model_spec: str,
) -> EvalCaseResult:
    """Execute one `EvalTask` inside a fresh temporary directory and score pass/fail."""
    provider, _, model_id = model_spec.partition(":")
    start = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix=f"mini-pup-eval-{task.id}-") as tmp:
        root = Path(tmp)
        for rel_path, content in task.setup_files.items():
            target = root / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        deps = WorkspaceDeps(workspace_root=root, permission_mode="full")
        turn = await ask_stream(task.prompt, model=model, deps=deps)

        passed = True
        details: list[str] = []

        for expected in task.expected_substrings:
            if expected not in turn.output:
                passed = False
                details.append(f"missing expected text '{expected}'")

        if task.verify_cmd:
            proc = await asyncio.create_subprocess_exec(
                *task.verify_cmd,
                cwd=str(root),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=30)
            except TimeoutError:
                proc.kill()
                await proc.communicate()
                passed = False
                details.append("verify_cmd timed out after 30s")
            else:
                if proc.returncode != 0:
                    passed = False
                    combined = (
                        stdout_b.decode("utf-8", errors="replace")
                        + stderr_b.decode("utf-8", errors="replace")
                    ).strip()
                    details.append(f"verify_cmd failed (rc={proc.returncode}): {combined[-300:]}")

    elapsed = time.perf_counter() - start
    cost = estimate_turn_cost_usd(
        turn.usage,
        provider=provider or "unknown",
        model_id=model_id or model_spec,
    )
    return EvalCaseResult(
        task_id=task.id,
        category=task.category,
        passed=passed,
        elapsed_seconds=round(elapsed, 3),
        requests=turn.usage.requests,
        input_tokens=turn.usage.input_tokens,
        output_tokens=turn.usage.output_tokens,
        total_tokens=turn.usage.total_tokens,
        cost_usd=float(cost or Decimal(0)),
        detail="; ".join(details) if details else "ok",
    )


async def run_eval_suite(
    tasks: list[EvalTask],
    *,
    model_spec: str,
    model: Model | str | None = None,
) -> EvalReport:
    """Run all eval tasks and compute Pass@1, average latency, and token/cost totals."""
    active_model: Model | str = (
        model if model is not None else ModelFactory().create(model_spec).model
    )
    results: list[EvalCaseResult] = []
    for task in tasks:
        results.append(await run_single_eval(task, model=active_model, model_spec=model_spec))

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    avg_latency = round(sum(r.elapsed_seconds for r in results) / total, 3) if total else 0.0
    total_tokens = sum(r.total_tokens for r in results)
    total_cost = round(sum(r.cost_usd for r in results), 6)

    return EvalReport(
        model_spec=model_spec,
        passed_count=passed,
        total_count=total,
        pass_rate=round((passed / total) * 100.0, 2) if total else 0.0,
        avg_latency_seconds=avg_latency,
        total_tokens=total_tokens,
        total_cost_usd=total_cost,
        results=results,
    )


def format_swebench_prediction(
    *,
    instance_id: str,
    model_name: str,
    patch: str,
) -> str:
    """Serialize a single SWE-bench Lite prediction line (JSONL format)."""
    record = SWEBenchPrediction(
        instance_id=instance_id,
        model_name_or_path=model_name,
        model_patch=patch,
    )
    return record.model_dump_json()


def load_swebench_instances(jsonl_path: Path, *, limit: int | None = None) -> list[SWEBenchInstance]:
    """Load SWE-bench Lite instances from a JSONL file."""
    if limit is not None and limit <= 0:
        return []
    instances: list[SWEBenchInstance] = []
    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        instances.append(SWEBenchInstance.model_validate(json.loads(stripped)))
        if limit is not None and len(instances) >= limit:
            break
    return instances


def _run_git(repo_dir: Path, *args: str) -> str:
    """Run a git command inside `repo_dir` and return its stdout."""
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return proc.stdout


def prepare_repo_checkout(repo_slug: str, base_commit: str, repos_dir: Path) -> Path:
    """Clone `repo_slug` on first use and hard-reset it to `base_commit`.

    The clone is reused across instances, so the reset must also clear any
    intent-to-add index entries left behind by :func:`extract_repo_patch`.
    """
    repos_dir.mkdir(parents=True, exist_ok=True)
    repo_dir = repos_dir / repo_slug.replace("/", "__")
    if not (repo_dir / ".git").exists():
        subprocess.run(
            ["git", "clone", f"https://github.com/{repo_slug}.git", str(repo_dir)],
            check=True,
        )
    _run_git(repo_dir, "checkout", "--force", base_commit)
    _run_git(repo_dir, "reset", "--hard", base_commit)
    _run_git(repo_dir, "clean", "-fdx")
    return repo_dir


def extract_repo_patch(repo_dir: Path) -> str:
    """Return the agent's full `git diff` against `HEAD`, including new files.

    Plain `git diff` only reports tracked modifications, which would silently drop
    every file the agent created with `write_file`. Marking untracked files as
    intent-to-add first makes them appear in the diff (and still respects
    `.gitignore`, so build artifacts stay out of the prediction).
    """
    _run_git(repo_dir, "add", "--all", "--intent-to-add")
    return _run_git(repo_dir, "diff", "HEAD")
