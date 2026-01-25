# Time Manager MCP (STDIO Server)

一个基于 SQLite 的 MCP STDIO Server：让 Codex/LLM 通过 MCP tools 读写任务、状态、计划与日志，并返回可口播的指标面板数据。

不提供 GUI；所有“面板数值”由工具计算返回，LLM 负责口播与推理。

## 环境要求

- Windows 11（其他系统也可用）
- Python >= 3.11

## 安装

推荐使用 `uv`，也支持 `pip`。

### 方式 A：uv

```powershell
pip install uv
uv pip install -e .
```

### 方式 B：pip

```powershell
pip install -e .
```

## 数据库（SQLite）

- 默认位置：`./data/app.db`（相对于启动时的当前工作目录 `cwd`）
- 可用环境变量覆盖：`TIME_MANAGER_MCP_DB_PATH`（例如 `<ABS_PATH_TO_DB_FILE>`）

## 手动运行（STDIO）

```powershell
python -m time_manager_mcp
```

注意：STDIO 模式下不要向 stdout 打印任何内容（会破坏 MCP 通道）；日志输出到 stderr。

## 在 Codex CLI 里添加 MCP Server

### 命令示例

```powershell
codex mcp add time_manager_mcp -- python -m time_manager_mcp
```

### `~/.codex/config.toml` 片段示例

把 `cwd` 改成你本机的仓库路径：

```toml
[mcp_servers.time_manager_mcp]
command = "python"
args = ["-m", "time_manager_mcp"]
cwd = "<ABS_PATH_TO_THIS_REPO>"
```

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
