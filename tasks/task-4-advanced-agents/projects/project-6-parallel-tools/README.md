# 项目 6：并行工具调用与权限控制 Agent

## 学习目标

- 通过 `asyncio.gather` 并发执行同一轮中互相独立的安全工具；有数据依赖的工具分到后续轮次。
- 通过工具注册表白名单区分安全/危险工具；危险删除逐项要求人工确认。
- 用 `TaskState` 隔离单次请求的消息历史和结果；路径必须限制在 workspace 内。

## 运行

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python main.py
```

示例输入：`读取 doc1.txt 和 doc2.txt，统计各自字数并提取关键词，最后汇总。`
危险操作示例：`删除 doc1.txt`。程序会询问确认，只有输入 `yes` 才会删除。

默认工作目录是当前项目下的 `workspace/`。可用环境变量 `AGENT_WORKSPACE`、`OLLAMA_URL`、`OLLAMA_MODEL` 修改。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试使用 mock 模型，不需要启动 Ollama。
