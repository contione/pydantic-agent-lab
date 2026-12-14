# Day 1：项目脚手架与第一个 `pydantic-ai` Agent

> 分支：`feat/day-01-first-agent`  
> 目标：跑通 `Model -> Agent -> AgentRunResult` 最小闭环，实现 `mini-pup ask` 命令并完成单元测试与 `deepseek-v4-flash` 真实调用验证。

---

## 1. 今天具体实现了什么

1. **搭建了 `mini-pup` 的第一个可运行 AI 对话命令**：
   - 新增 `mini-pup ask "<问题>"`，默认对接 DeepSeek 官方兼容接口（`deepseek-v4-flash`、`https://api.deepseek.com`、`DEEPSEEK_API_KEY`）。
   - 支持通过 `--model / -m`、`--base-url`、`--api-key-env` 覆盖目标模型、中转站地址和环境变量名。
   - 自动加载本地 `.env` 文件（`python-dotenv`），缺失密钥时给出清晰的错误提示而非直接抛原始堆栈。
   - 终端使用 `rich.markdown.Markdown` 渲染模型回复，并展示耗时、请求次数及 `input / output / total` token 统计。
2. **建立了离线确定性测试基线**：
   - 使用 `pydantic-ai` 内置的 `TestModel` 编写了不依赖外网和真实 API Key 的单元测试，确保后续 21 天迭代可以快速回归。
3. **适配了 `pydantic-ai v2.81.0` 最新 API**：
   - 实测发现 `result.usage` 在新版中已从方法 `.usage()` 升级为属性 `.usage`，已第一时间修正并消除所有弃用警告。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/agent.py` | **新增** | Day 1 核心逻辑模块。封装了 `build_openai_compatible_model()`（组装 `OpenAIProvider` + `OpenAIChatModel` 并校验 API Key）、`create_agent()`（构造 `Agent[None, str]`）和 `ask_once()`（执行 `agent.run_sync()` 返回 `AgentRunResult`）。 |
| `src/agent_lab/cli.py` | **修改** | 命令行入口。更新了 `status` 的当前阶段显示；新增了 `ask` 子命令，负责解析 CLI 参数、加载 `.env`、展示加载状态动画、Markdown 渲染回复以及打印 `usage` 统计信息。 |
| `tests/test_day01_ask.py` | **新增** | Day 1 单元测试。包含 3 个用例：① 使用 `TestModel` 验证 `ask_once()` 正确返回文本与 `usage`；② 验证缺失 API Key 环境变量时抛出友好提示；③ 通过 `CliRunner` 验证 `mini-pup ask` 命令端到端输出。 |
| `pyproject.toml` | **修改** | 补充 `[tool.pytest.ini_options]` 设置 `asyncio_default_fixture_loop_scope = "function"`，消除 `pytest-asyncio` 弃用警告。 |
| `AGENTS.md` | **修改** | 固化每日迭代规范：每天单开分支、必写 `docs/days/day-XX.md` 详细文档、默认使用 `deepseek-v4-flash` 做真实调用验证。 |
| `docs/days/day-01.md` | **新增** | 本学习与变更记录文档。 |

---

## 3. 核心概念与源码拆解（今天要掌握的 4 个对象）

```text
OpenAIProvider(base_url, api_key)
        │
        ▼
OpenAIChatModel(model_name, provider=...)
        │
        ▼
Agent(model=..., instructions=...)
        │  agent.run_sync(prompt)
        ▼
AgentRunResult[str]  ──► .output (最终文本)
                     ──► .usage  (requests / input_tokens / output_tokens / total_tokens)
```

1. **`OpenAIProvider`**：负责连接层（`base_url`、`api_key`、HTTP 客户端）。这就是为什么同一个 `OpenAIChatModel` 可以无缝对接 DeepSeek、Moonshot、中转站或本地代理。
2. **`OpenAIChatModel`**：负责协议层，走标准的 `/v1/chat/completions` 接口（与 Code Puppy 1.0 的 `openai-chat:` 前缀完全对应）。
3. **`Agent[DepsT, OutputT]`**：核心编排对象。Day 1 先用最简形态 `Agent[None, str]`（无依赖注入、输出纯文本），Day 4 会升级为强类型 `DepsT` 和 `BaseModel` 输出。
4. **`TestModel`**：`pydantic-ai` 官方提供的测试替身模型，让 Agent 逻辑可以在不花钱、不联网的情况下做 100% 确定性的单元测试。

---

## 4. 如何运行与验证

```powershell
# 1. 代码规范检查
uv run ruff check .

# 2. 运行离线单元测试（不消耗 Token）
uv run pytest -v

# 3. 实测调用 deepseek-v4-flash（需确保系统环境变量 DEEPSEEK_API_KEY 已配置）
uv run mini-pup ask "用一句话介绍什么是 pydantic-ai，不超过40字。"
```

### 本日实测输出示例
```text
pydantic-ai 是类型安全的 Python AI 智能体开发框架。

model=deepseek-v4-flash | time=1.70s | requests=1 | in=70 | out=342 | total=412
```

---

## 5. 明日预告（Day 2）

明天我们将把硬编码的 `OpenAIChatModel` 升级为 **多 Provider 模型工厂（`ModelFactory`）**，像 Code Puppy 1.0 一样支持 `deepseek:...`、`anthropic:...`、`moonshotai:...`、`openai-chat:...` 统一前缀解析和配置文件管理。
