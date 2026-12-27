# Task 4：Advanced Agents 项目

本周按任务文档实现了 4 个独立、可运行、无 Agent 框架的项目。每个项目都有自己的 `main.py`、`requirements.txt`、README 和单元测试。

| 项目 | 目录 | 本周核心 |
|---|---|---|
| 项目 6 | `projects/project-6-parallel-tools/` | 并行工具调用、危险操作确认、工作目录白名单、任务状态隔离 |
| 项目 7 | `projects/project-7-plan-solve/` | Planner/Solver 分工、结构化计划、子任务状态、失败任务单独重试 |
| 项目 8 | `projects/project-8-rag/` | 清洗分块、Ollama embedding、NumPy 手写余弦 Top-K、证据增强回答 |
| 项目 9 | `projects/project-9-self-reflection/` | CSV 任务规划、Python 确定性计算、独立反思、遗漏补算和轮数限制 |

## 环境准备

Python 3.10+。各目录依赖分别安装，项目 8 需要 NumPy；需要调用模型的运行示例还需启动 Ollama。

先准备模型：

```powershell
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
```

项目运行前进入相应项目目录，然后：

```powershell
python -m pip install -r requirements.txt
python main.py
```

项目 6 默认创建 `workspace/doc1.txt`。项目 7 需要 `notes/` 中的 Markdown 文档，默认会创建一份样例；输出写入 `notes_summary/`。项目 8 的文档放在 `knowledge_base/`，目录空时会创建演示文档。项目 9 的 CSV 放在 `workspace/`，默认会创建 `sales_data.csv` 样例。

## 测试

每个项目目录均可独立运行：

```powershell
python -m unittest discover -s tests -v
```

测试使用 mock 模型，不需要 Ollama。四个项目当前共 18 项测试，全部通过。

## 安全与范围说明

- 文件读写和 CSV 输入均限制在各项目工作目录；项目 6 的 `delete_file` 每次执行前都会要求人工确认。
- 项目 8 的向量库只保存在内存中；程序退出后重新索引文档。这符合本阶段的手写基础版目标。
- 项目 9 的数值统计由 Python 完成，LLM 用于解析意图和提出反思意见；程序还会独立复核结果，避免只依赖模型自我评价。
- Planner/Solver 和反思环节仍依赖小模型正确输出 JSON，程序对格式、权限、路径和轮数做了边界检查；正式运行需要 Ollama 服务及上述模型。
