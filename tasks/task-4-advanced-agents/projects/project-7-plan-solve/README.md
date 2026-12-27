# 项目 7：分层规划 Agent（Plan & Solve）

## 学习目标

- Planner 只拆解用户任务并输出结构化子任务；Solver 每次执行一个子任务。
- 子任务有独立状态、结果、错误与尝试次数；失败时下游任务标记为 skipped。
- 依赖型流水线按计划顺序执行，失败子任务可单独重试。
- 标准 Markdown 流水线由 Harness 按计划子任务确定性调度工具；模型负责规划和逐篇生成摘要，不负责猜路径或重复调用工具。

## 运行

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python main.py
```

示例：`处理 notes 下全部 Markdown：读取每篇、生成摘要并保存到 notes_summary，最后统计总字符数。`

默认输入目录为 `notes/`，输出目录为 `notes_summary/`。每篇摘要保存为 `<原文件名>_summary.md`。总字符数按当前实现统计，并忽略空白字符。可使用 `AGENT_WORKSPACE`、`AGENT_OUTPUT_DIR`、`OLLAMA_URL`、`OLLAMA_MODEL` 环境变量配置。

## 测试

```powershell
python -m unittest discover -s tests -v
```

自动化测试通过 mock 模型覆盖多文件端到端流水线，不需要启动 Ollama；真实运行的摘要生成仍需要 Ollama。
