# Day 2：多模型工厂与安全密钥管理

> 分支：`feat/day-02-model-factory`  
> 目标：参考 Code Puppy 1.0 架构，实现 `provider:model_id` 规范解析、分层 TOML 配置加载、基于 `SecretStr` 的安全密钥管理以及支持 DeepSeek / OpenAI / Anthropic / MoonshotAI / 通用 OpenAI-Compatible 中转站的 `ModelFactory`。

---

## 1. 今天具体实现了什么

1. **强类型配置与安全密钥管理（`src/agent_lab/config.py`）**：
   - 使用 Pydantic v2 定义 `ProviderConfig` 与 `AppConfig`，配置中**只存环境变量名（`api_key_env`）而不存明文密钥**。
   - 支持 Python 3.11+ 标准库 `tomllib` 分层加载配置（优先级从低到高）：
     1. 内置默认配置（预置 `deepseek`、`openai`、`openai-chat`、`anthropic`、`moonshotai` 及常用别名 `fast` / `claude` / `gpt` / `kimi`）
     2. 用户全局配置 `~/.mini_pup/config.toml`
     3. 项目级配置 `./mini-pup.toml`（或 `MINI_PUP_CONFIG` 环境变量）
     4. CLI 显式 `--config / -c` 参数
   - 新增 `resolve_secret()` 与 `mask_secret()`，将环境变量密钥封装为 `pydantic.SecretStr`（打印与日志自动脱敏），缺失时抛出带清晰提示的 `MissingSecretError`。
2. **多 Provider 模型工厂（`src/agent_lab/model_factory.py`）**：
   - 实现 `parse_model_spec()`，强制规范格式并支持别名：
     - 标准前缀格式：`deepseek:deepseek-v4-flash`、`anthropic:claude-sonnet-4-5`、`openai-chat:qwen/qwen3-coder`
     - 快捷别名：`claude`、`kimi`、`gpt`、`fast`（均从 `default_providers()` 动态派生，零重复硬编码）
   - 支持通过环境变量 `MINI_PUP_MODEL` 覆盖全局默认模型（无需修改代码或配置文件）。
   - 彻底清理了 Day 1 在 `agent.py` 中遗留的 `DEFAULT_MODEL` / `DEFAULT_BASE_URL` / `build_openai_compatible_model()` 重复定义，保持单一事实来源（Single Source of Truth）。
   - 实现 `ModelFactory.create()`，按 `ProviderConfig.kind` 分发构造 `pydantic-ai` 原生 Provider 与 Model：
     - `deepseek` -> `DeepSeekProvider` + `OpenAIChatModel`
     - `openai` -> `OpenAIProvider` + `OpenAIChatModel`
     - `openai-chat` -> `OpenAICompatibleProvider` + `OpenAIChatModel`（用于三方中转站/网关/本地模型）
     - `anthropic` -> `AnthropicProvider` + `AnthropicModel`
     - `moonshotai` -> `MoonshotAIProvider` + `OpenAIChatModel`
3. **CLI 升级与可观测配置列表（`src/agent_lab/cli.py`）**：
   - 改造 `mini-pup ask` 接入 `ModelFactory`，支持 `-m provider:model_id`、别名、`--base-url`、`--api-key-env`、`--config` 覆盖。
   - 新增 `mini-pup models` 子命令，用 Rich Table 一览所有已注册 Provider、默认模型、Base URL、环境变量名及 Key 配置状态（`configured` / `missing`）与别名表。
   - 新增配置模板文件 `mini-pup.example.toml` 演示自定义中转站与别名配置方式。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/config.py` | **新增** | 定义 `ProviderConfig`、`AppConfig`、`MissingSecretError`；实现分层 TOML 配置加载与合并（`load_config()`）；提供 `resolve_secret()`（返回 `SecretStr`）、`has_secret()`、`mask_secret()`。 |
| `src/agent_lab/model_factory.py` | **新增** | 定义 `ModelSpec` 与 `ResolvedModel`；实现 `parse_model_spec()`（前缀/别名/向后兼容解析）和 `ModelFactory.create()`（统一构造 DeepSeek / OpenAI / Anthropic / MoonshotAI / OpenAI-Compatible 模型实例）。 |
| `src/agent_lab/agent.py` | **修改** | 更新 `DEFAULT_MODEL` 为规范格式 `deepseek:deepseek-v4-flash`，并让兼容函数 `build_openai_compatible_model()` 复用 `resolve_secret()`。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 阶段显示；新增 `resolve_model()` 与 `mini-pup models` 子命令；将 `mini-pup ask` 切换至 `ModelFactory` 并采用 Typer 现代 `Annotated` 参数声明消除 `B008` 警告。 |
| `mini-pup.example.toml` | **新增** | 示例配置文件，展示如何切换 Moonshot 国内地址、注册自定义 `openai-chat` 中转站以及定义模型别名。 |
| `tests/test_day01_ask.py` | **修改** | 更新 CLI 测试中的 mock 目标以适配 Day 2 的 `cli.resolve_model()`。 |
| `tests/test_day02_model_factory.py` | **新增** | Day 2 单元测试（11 个用例）：覆盖 spec 解析、未知 provider 报错、`SecretStr` 脱敏与缺失报错、TOML 配置合并与自定义 provider、4 大内置 provider 工厂构造、`openai-chat` 强制 `base_url` 校验、`mini-pup models` 与 `mini-pup ask -m anthropic:...` CLI 验证。 |
| `docs/days/day-02.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
  "-m deepseek:deepseek-v4-flash"  /  "-m claude"  /  "mini-pup.toml"
                      │
                      ▼
        config.load_config()  ──►  AppConfig (providers + aliases)
                      │
                      ▼
      parse_model_spec(raw, cfg) ──► ModelSpec(provider, model_id)
                      │
                      ▼
     resolve_secret(api_key_env) ──► SecretStr("**********")
                      │
                      ▼
       ModelFactory.create()  ──┬──► DeepSeekProvider    + OpenAIChatModel
                                ├──► OpenAIProvider      + OpenAIChatModel
                                ├──► OpenAICompatible... + OpenAIChatModel
                                ├──► AnthropicProvider   + AnthropicModel
                                └──► MoonshotAIProvider  + OpenAIChatModel
```

1. **为什么不用一个 `OpenAIProvider` 走天下？**
   - 在 `pydantic-ai` 中，每个专用 Provider（如 `DeepSeekProvider`、`MoonshotAIProvider`）不仅封装默认 `base_url` 和 `api_key_env`，还绑定了对应的 **`ModelProfile`**（例如 DeepSeek V4 的 `reasoning_content` 回传、`max_tokens` 限制，Kimi 的 `thinking` 关闭参数）。
   - 对于非官方透明代理或三方聚合网关，使用 `OpenAICompatibleProvider(name, base_url=..., api_key=...)` 能避免把 OpenAI 专属字段或 `OPENAI_API_KEY` 误发给第三方服务。
2. **为什么配置与密钥必须解耦？**
   - `mini-pup.toml` 可以安全提交进 Git 或在不同机器间共享，因为它只保存 `api_key_env = "DEEPSEEK_API_KEY"`；真正的密钥由环境变量或本地 `.env` 提供，进入内存后立刻包装为 `pydantic.SecretStr`，防止在 traceback、日志或调试输出中意外泄露。
3. **Typer + `Annotated` 规范**：
   - 将 `param: Path | None = typer.Option(...)` 写为 `param: Annotated[Path | None, typer.Option(...)] = None`，既符合现代 Python 类型注解规范，又能通过 Ruff `B008` 检查。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**15 passed in 14.10s**（Day 1 的 4 个用例 + Day 2 的 11 个用例全部通过）

### 4.2 `mini-pup models` 输出

```text
Default model: deepseek:deepseek-v4-flash
Providers: anthropic (missing), deepseek (configured), moonshotai (missing), openai (configured), openai-chat (configured)
Aliases  : claude, deepseek, fast, gpt, kimi
```

### 4.3 真实模型冒烟测试（`deepseek:deepseek-v4-flash`）

```powershell
uv run mini-pup ask -m deepseek:deepseek-v4-flash "用一句话说明 provider:model_id 这种模型命名规范的好处，不超过40字。"
```

实测输出：

```text
明确区分不同厂商的同名模型，避免歧义并便于路由。

model=deepseek:deepseek-v4-flash | time=0.70s | requests=1 | in=74 | out=70 | total=144
```

---

## 5. 明日预告（Day 3）

明天我们将把 `mini-pup ask` 升级为 **异步流式输出（`agent.run_stream()`）与 Rich 终端实时 Markdown 渲染**，并支持 `Ctrl+C` 优雅中断。
