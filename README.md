# Time Manager MCP Server

一个“AI 驱动的时间规划管理” MCP STDIO Server：让 Codex（LLM）通过 MCP tools 读写任务库、当前状态、日志、计划，并获取计算好的指标。  
本项目不提供 GUI；所有“控制面板”的数值由工具计算返回，LLM 负责口播与推理。

## 环境要求

- Windows 11
- Python >= 3.11

## 安装依赖

优先 `uv`，其次 `pip`。

### 方式 A：uv

```powershell
cd D:\winter_task_manager_mcp(1)
pip install uv
uv pip install -e .
```

### 方式 B：pip

```powershell
cd D:\winter_task_manager_mcp(1)
pip install .
```

## 数据库

- SQLite 单文件：`./data/app.db`
- 首次启动会自动创建 `./data/` 目录与所有表结构。

## 手动运行（STDIO）

```powershell
cd D:\winter_task_manager_mcp(1)
python -m time_manager_mcp
```

注意：STDIO 模式下不要向 stdout 打印任何内容（会破坏 MCP 通道）；日志应输出到 stderr。

## 在 Codex CLI 里添加 MCP Server

### 命令示例

```powershell
codex mcp add time_manager_mcp -- python -m time_manager_mcp
```

### `~/.codex/config.toml` 片段示例

```toml
[mcp_servers.time_manager_mcp]
command = "python"
args = ["-m", "time_manager_mcp"]
cwd = "D:\\winter_task_manager_mcp(1)"
```

## state_current.note 建议槽位

`state_current.note` 是自由文本，但建议按以下槽位组织，便于 LLM 口播与规划：

1. 专注/执行状态
2. 固定约束
3. 目标变化
4. 环境/资源限制
5. 风险与干扰源

## 最小调用示例（按顺序）

1) `tasks_upsert`

```json
{
  "tasks": [
    {"title": "线性代数刷题", "category": "math", "course_minutes": 240, "estimate_factor": 1.3},
    {"title": "Python 刷题", "category": "python", "course_minutes": 180},
    {"title": "Linux 基础", "category": "linux", "course_minutes": 120}
  ]
}
```

2) `state_set_current`

```json
{"energy": "mid", "note": "1) 专注：轻度疲劳但可持续\\n2) 约束：21:30 后不学\\n3) 目标：优先 python\\n4) 资源：只有笔记本\\n5) 风险：消息打断"}
```

3) `plan_save_day`

```json
{
  "plan": {
    "date": "2026-01-24",
    "energy": "mid",
    "availability_slots": [{"start": "19:30", "end": "22:30"}],
    "items": [
      {
        "start": "19:30",
        "end": "20:30",
        "task_id": "YOUR_TASK_ID",
        "minutes": 60,
        "video_from": "45",
        "video_to": "46",
        "note": "高数：看第45-46集"
      }
    ]
  }
}
```

4) `dashboard_get_metrics`

```json
{"week_start": "2026-01-20", "week_end": "2026-01-26"}
```
