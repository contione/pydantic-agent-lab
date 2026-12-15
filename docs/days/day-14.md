# Day 14：MCP（Model Context Protocol）客户端接入

> 分支：`feat/day-14-mcp-client`  
> 目标：直接使用 `pydantic-ai v2` 原生 `MCPToolset`（`StdioTransport` / `StreamableHttpTransport`）从 `mcp_servers.json` 加载外部 MCP 工具，支持 `enabled` / `defer_loading` 控制，提供 `/mcp` 与 `mini-pup mcp` 管理命令。

---

## 1. 今天具体实现了什么

1. **原生 MCP 客户端配置加载器（`src/agent_lab/mcp_client.py`）**：
   - 适配 `pydantic-ai v2.81.0` 最新 API：使用 `MCPToolset(StdioTransport(...))` 与 `MCPToolset(StreamableHttpTransport(...))`（v1 的 `MCPServerStdio` 已在 v2 移除）；
   - 按 `./mcp_servers.json` → `~/.mini_pup/mcp_servers.json` 自动发现配置，使用 Pydantic v2 `MCPServerEntry` 校验，支持 `enabled` 与 `defer_loading` 开关；
   - 新增示例配置文件 `mcp_servers.example.json`。
2. **Agent 生命周期托管与 CLI/REPL 管理（`src/agent_lab/agent.py`、`src/agent_lab/repl.py`、`src/agent_lab/cli.py`）**：
   - `create_agent()` / `ask_stream()` 支持 `extra_toolsets`，通过 `async with agent:` 正确托管 MCP 子进程与连接生命周期；
   - 新增 `/mcp` 斜杠命令与 `mini-pup mcp` 子命令展示已配置的 MCP 服务器状态。
3. **离线与真实 stdio MCP 集成测试（`tests/test_day14_mcp.py`）**：
   - 启动真实的本地 `mcp.server.mcpserver.MCPServer`（mcp 2.x）子进程通过 `StdioTransport` 与 `mini-pup` 端到端调用 `multiply_magic(6, 7) -> 42`。

---

## 2. 本次新增 / 修改了哪些文件及各自作用

| 文件路径 | 变更类型 | 作用说明 |
| :--- | :--- | :--- |
| `src/agent_lab/mcp_client.py` | **新增** | `MCPServerEntry`、`load_mcp_config()` 与 `build_mcp_toolsets()`（对接原生 `MCPToolset`）。 |
| `mcp_servers.example.json` | **新增** | 标准 `mcpServers` 配置示例（stdio 与 Streamable HTTP）。 |
| `src/agent_lab/agent.py` | **修改** | 支持 `extra_toolsets` 并在 `ask_stream()` 中通过 `async with agent:` 管理 MCP 连接生命周期。 |
| `src/agent_lab/repl.py` | **修改** | 新增 `render_mcp_table()` 与 `/mcp` 斜杠命令。 |
| `src/agent_lab/cli.py` | **修改** | 流式调用自动挂载工作区 `mcp_servers.json`；新增 `mini-pup mcp` 子命令并更新 `status`。 |
| `tests/test_day14_mcp.py` | **新增** | Day 14 测试（3 个用例，含真实 stdio MCP Server 子进程端到端调用）。 |
| `docs/days/day-14.md` | **新增** | 本日学习与变更记录文档。 |

---

## 3. 本地测试与真实模型验证结果

- `uv run ruff check .`：**All checks passed!**
- `uv run pytest -v`：**63 passed in 16.49s**
- 真实模型验收（`deepseek:deepseek-v4-flash` + 临时目录 `mcp_servers.json` 启动本地 stdio MCP Server）：
  自动发现并调用 `🔧 get_mcp_secret({})`，2.57s 准确返回 `MCP-LIVE-OK-2026`。

---

## 4. 明日预告（Day 15）

明天进入 **Day 15：Subagent 子 Agent 委派与并行探索**，实现只读 `Research Subagent` 与 `delegate_tasks` 并发调研工具，避免主上下文被大段探索日志污染。
