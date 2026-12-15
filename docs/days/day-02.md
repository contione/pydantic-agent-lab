# Day 2：多模型工厂与安全密钥管理

> 分支：`feat/day-02-model-factory`  
> 目标：参考 Code Puppy 1.0 架构，基于 `pydantic-ai` 原生 `infer_model()` 打造极简薄层 `ModelFactory`，实现 `provider:model_id` 规范解析、分层 TOML 配置加载、自定义中转站扩展与基于 `SecretStr` 的安全密钥管理。

---

## 1. 今天具体实现了什么

1. **极简薄层多模型工厂（`src/agent_lab/model_factory.py`）**：
   - **不重复造轮子**：所有 `pydantic-ai` 原生内置 Provider（`deepseek`、`anthropic`、`openai`、`moonshotai`、`google`、`openrouter`、`ollama`、`groq` 等 35+ 家）直接委托给 `pydantic_ai.models.infer_model()`，零硬编码 `if/elif` 分支。
   - **覆盖官方 Provider 参数**：当用户在 `mini-pup.toml` 或 CLI 中覆盖了 `base_url` / `api_key_env`（例如把 Moonshot 切到国内地址 `https://api.moonshot.cn/v1`）时，利用 `infer_model(..., provider_factory=...)` 注入自定义的 `infer_provider_class(name)(...)`。
   - **自定义 OpenAI 兼容中转站**：对 `pydantic-ai` 不认识的自定义名称（如 `my-relay:claude-sonnet-4-5`）或 `mode = "openai-compatible"`，自动用 `OpenAICompatibleProvider` + `OpenAIChatModel` 实例化。
2. **分层配置与安全密钥管理（`src/agent_lab/config.py`）**：
   - 使用 Pydantic v2 定义 `ProviderOverride` 与 `AppConfig`，配置中**只存环境变量名（`api_key_env`）而不存明文密钥**。
   - 支持 Python 3.11+ 标准库 `tomllib` 分层加载（优先级从低到高）：
     1. `AppConfig()` 默认值
     2. 用户全局配置 `~/.mini_pup/config.toml`
     3. 项目级配置 `./mini-pup.toml`（或 `MINI_PUP_CONFIG` 环境变量）
     4. CLI 显式 `--config / -c` 参数
     5. 环境变量 `MINI_PUP_MODEL`（覆盖默认模型）
   - 新增 `resolve_secret()` 与 `mask_secret()`，将密钥包装为 `pydantic.SecretStr` 自动脱敏，缺失时抛出 `MissingSecretError`。
3. **持续重构（清除 Day 1 历史包袱）**：
   - 彻底删除 `agent.py` 中 Day 1 遗留的 `DEFAULT_MODEL`、`DEFAULT_BASE_URL`、`DEFAULT_API_KEY_ENV` 和 `build_openai_compatible_model()`，让 `agent.py` 回归单一职责，并将“每日持续重构、不留兼容包袱”写入 `AGENTS.md`。
4. **CLI 升级（`src/agent_lab/cli.py`）**：
   - `mini-pup ask` 接入 `ModelFactory`，支持 `-m provider:model_id`、别名、`--base-url`、`--api-key-env`、`--config`。
   - 新增 `mini-pup models` 子命令展示当前默认模型、自定义 Provider / 覆盖项及密钥配置状态和别名表。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/config.py` | **新增** | 定义 `ProviderOverride`、`AppConfig`、`MissingSecretError`；实现分层 TOML 配置加载与 `MINI_PUP_MODEL` 环境变量覆盖；提供 `resolve_secret()`（返回 `SecretStr`）、`has_secret()`、`mask_secret()`。 |
| `src/agent_lab/model_factory.py` | **新增** | 定义 `ModelSpec`、`ResolvedModel`、`is_builtin_provider()`、`parse_model_spec()` 与 `ModelFactory`：原生 Provider 直接委托 `infer_model()`，覆盖参数通过 `provider_factory` 注入，自定义中转站走 `OpenAICompatibleProvider`。 |
| `src/agent_lab/agent.py` | **重构** | 删除 Day 1 遗留的重复常量与 `build_openai_compatible_model()`，仅保留纯粹的 `create_agent()` 与 `ask_once()`。 |
| `src/agent_lab/cli.py` | **修改** | 更新 `status` 阶段显示；新增 `resolve_model()` 与 `mini-pup models` 子命令；将 `mini-pup ask` 切换至 `ModelFactory` 并使用 Typer `Annotated` 参数声明。 |
| `mini-pup.example.toml` | **新增** | 示例配置文件，演示如何覆盖内置 Provider 的 `base_url`、注册自定义 OpenAI 兼容中转站以及配置模型别名。 |
| `AGENTS.md` | **修改** | 新增“持续重构（不留兼容包袱）”开发规范。 |
| `tests/test_day01_ask.py` | **重构** | 移除对已删除兼容函数的测试，适配 `cli.resolve_model()`。 |
| `tests/test_day02_model_factory.py` | **新增** | Day 2 单元测试（12 个用例）：覆盖 spec 解析、分层 TOML 与 `MINI_PUP_MODEL` 覆盖、`SecretStr` 脱敏、原生 `infer_model` 委托、原生 Provider `base_url` / `api_key_env` 覆盖、自定义中转站校验及 CLI 端到端测试。 |
| `docs/days/day-02.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 核心概念与框架 API 解析

```text
  "-m <provider>:<model_id>"  /  "-m <alias>"  /  "mini-pup.toml"  /  "MINI_PUP_MODEL"
                                        │
                                        ▼
                       config.load_config()  ──►  AppConfig
                                        │
                                        ▼
                      parse_model_spec(raw, cfg) ──► ModelSpec
                                        │
                                        ▼
                             ModelFactory.create()
                     ┌──────────────────┼──────────────────┐
                     ▼                  ▼                  ▼
              原生无覆盖           原生有覆盖          自定义中转站
        infer_model(canonical)  infer_model(         OpenAICompatibleProvider
        (免费支持35+内置厂商)    canonical,           + OpenAIChatModel
                                 provider_factory=...)
```

1. **为什么不应该手写 `if provider == "deepseek" / "openai" / "anthropic"`？**
   - `pydantic-ai` 自身已经维护了 `infer_model()` 与 `infer_provider_class()`，覆盖 35+ 家厂商及其专属的 `ModelProfile`（如 DeepSeek V4 的 `reasoning_content`、Anthropic 的 Prompt Caching、Kimi 的 thinking 参数）。
   - 更关键的是，`infer_model()` 原生暴露了 `provider_factory` 钩子：需要覆盖 `base_url` 或 `api_key_env` 时只需传入一个自定义工厂函数，完全不需要把模型分发逻辑重写一遍。
2. **那应用层还需要 `ModelFactory` 做什么？**
   - `infer_model()` 只负责“已知官方厂商”的模型实例化，不负责：
     1. 用户自定义名称的私有中转站（如 `my-relay:claude-sonnet-4-5`）；
     2. 分层 TOML 配置文件（`~/.mini_pup/config.toml` + `./mini-pup.toml`）与短别名；
     3. 统一的密钥环境校验与 `SecretStr` 封装。
   - 把职责切分清楚后，应用层代码量减半，扩展性反而提升了一个量级。

---

## 4. 本地测试与真实模型验证结果

### 4.1 代码规范与离线单元测试

```powershell
uv run ruff check .
uv run pytest -v
```

- `ruff check .`：**All checks passed!**（0 errors / 0 warnings）
- `pytest -v`：**16 passed**（全量离线单测通过）

### 4.2 真实模型冒烟测试（`deepseek:deepseek-v4-flash`）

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
