# File Batch Agent

本项目提供两个版本的本地多步骤 Markdown 文件处理 Agent。

- `main.py`（3.0 稳定流程版）：Harness 固定顺序调用工具，模型只负责生成总结。
- `main_agent.py`（3.1 模型规划版）：模型每轮决定一个 JSON Action；Python 校验并执行工具，再将 Observation 回传模型，直到模型报告完成或达到步数上限。

3.0 用于观察确定性 Harness 如何稳定执行固定工作流；3.1 用于练习模型自主拆解任务、逐轮调用工具和利用 Observation。两个版本共用相同的文件工具和安全边界。

## 安全范围

- 只读取 `agent_workspace/` 的 Markdown 直接子文件。
- 只向 `output/` 写入新的 Markdown 文件。
- 拒绝路径穿越和覆盖已有输出文件。
- 依据文件数量检查所需步骤是否超过 `MAX_STEPS`。

## 运行

确保 Ollama 正在运行且 `qwen2.5:3b` 可用，在项目目录运行：

```powershell
python -m pip install -r requirements.txt
python main.py
```

运行模型规划版 3.1：

```powershell
python main_agent.py
```

示例任务：

```text
找出 agent_workspace 中所有 Markdown 文件里包含“Agent”的段落，整理成学习总结并保存为 agent-summary.md。
```

测试（两个版本）：

```powershell
python -m unittest discover -s tests -v
```

完成后到 `output/` 检查生成的 Markdown 文件。输出文件已存在时程序拒绝覆盖；请在任务中指定另一个文件名。
