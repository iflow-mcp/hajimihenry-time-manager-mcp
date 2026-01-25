# Time Manager MCP（STDIO Server）

这是一个基于 SQLite 的 MCP STDIO Server：让 Codex/LLM 通过 MCP tools 读写任务、状态、计划与日志，并返回可口播的指标面板数据。

你通常不需要“手动运行”它；更推荐把它作为 MCP Server 配进 Codex CLI，由 Codex 自动拉起。

## 这是干什么用的（一句话）

把“时间规划/复盘/进度统计”变成一组可被 LLM 调用的本地工具：LLM 负责对话与规划，Server 负责把数据可靠地落到 SQLite 并计算面板指标。

## 适合谁 / 不适合谁

- 适合：你希望用对话方式做时间规划，但又想要“可追踪、可统计、可复盘”的结构化数据（而不是只存在聊天记录里）
- 不适合：你要一个带界面的 App（本项目不提供 GUI）；你要云端多端同步（默认是本地 SQLite）

## 它怎么工作

1. 你在 Codex/LLM 里说“我今天能学多久、想做什么”
2. LLM 调用 MCP tools（例如 `tasks_upsert` / `plan_save_day` / `tasklog_append`）
3. Server 把数据写入本地 SQLite，并返回指标（例如总进度、周完成分钟数、债务分钟数）
4. LLM 用返回的指标口播面板、调整计划、继续迭代

## 你能得到什么

- 一个本地 SQLite 数据库（默认在 `./data/app.db`），存任务/日志/计划/设置
- 一组 MCP tools（见下方）供 LLM 调用

## 环境要求

- Windows 11（其他系统也可用）
- Python >= 3.11

## 安装（在仓库根目录）

推荐用 `uv`，也支持 `pip`。

```powershell
# 方式 A：uv
pip install uv
uv pip install -e .

# 方式 B：pip
# pip install -e .
```

## 数据库位置（重要）

- 默认数据库：`./data/app.db`（相对于启动 MCP Server 时的 `cwd`）
- 想把数据放到仓库外（推荐）：设置环境变量 `TIME_MANAGER_MCP_DB_PATH`

例如（Windows，建议放 D 盘）：

```powershell
$env:TIME_MANAGER_MCP_DB_PATH = "D:\\time_manager_mcp\\data\\app.db"
```

## 配置到 Codex CLI（推荐用法）

### 方式 A：`codex mcp add`

```powershell
codex mcp add time_manager_mcp -- python -m time_manager_mcp
```

### 方式 B：编辑 `~/.codex/config.toml`

把 `cwd` 改成你本机的仓库绝对路径：

```toml
[mcp_servers.time_manager_mcp]
command = "python"
args = ["-m", "time_manager_mcp"]
cwd = "<ABS_PATH_TO_THIS_REPO>"
```

如果你需要固定数据库路径（推荐），请在启动 Codex 前设置 `TIME_MANAGER_MCP_DB_PATH`，或者把它写进系统环境变量里。

## 可用 Tools（给 LLM 调用）

- `tasks_upsert`
- `state_set_current`
- `plan_save_day`
- `tasklog_append`
- `debtlog_append`
- `settings_set`
- `context_get_snapshot`
- `dashboard_get_metrics`

## 最小调用示例（按顺序）

1) `tasks_upsert`

```json
{
  "tasks": [
    { "title": "线性代数刷题", "category": "math", "course_minutes": 240, "estimate_factor": 1.3 },
    { "title": "Python 刷题", "category": "python", "course_minutes": 180 },
    { "title": "Linux 基础", "category": "linux", "course_minutes": 120 }
  ]
}
```

2) `state_set_current`

```json
{
  "energy": "mid",
  "note": "1) 专注/执行状态：轻度疲劳但可持续\n2) 固定约束：01:30 后不学习\n3) 目标变化：优先 python\n4) 环境/资源限制：只有笔记本\n5) 风险与干扰源：消息打断"
}
```

3) `plan_save_day`

```json
{
  "date": "2026-01-24",
  "energy": "mid",
  "availability_slots": [{ "start": "19:30", "end": "22:30" }],
  "items": [
    {
      "start": "19:30",
      "end": "20:30",
      "task_id": "YOUR_TASK_ID",
      "minutes": 60,
      "video_from": "45",
      "video_to": "46",
      "note": "看视频 + 做随堂笔记"
    }
  ]
}
```

4) `dashboard_get_metrics`

```json
{ "week_start": "2026-01-20", "week_end": "2026-01-26" }
```

## 常见问题

- STDIO 模式不要向 stdout 打印任何内容（会破坏 MCP 通道）；日志请输出到 stderr。
- `category` 是普通字符串；你可以自由用 `math/python/linux/anything`。
