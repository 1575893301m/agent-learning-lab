# Task 3：短期记忆与错误重试 Agent

这是 Task 3 的第一个项目：本地文档整理 Agent。

## 学习目标

- 手写 ReAct 循环，不使用 Agent 框架；
- 用 `memory` 保存每轮 Thought、Action、Observation；
- 模型输出非法 JSON 时自动重试；
- 工具执行异常作为 Observation 返回模型；
- 模型根据历史和错误反馈继续规划下一步。

## 运行

先确保 Ollama 正在运行，并且本地有 `qwen2.5:3b`：

```powershell
python -m pip install -r requirements.txt
python main.py
```

测试时可以先输入项目目录，例如：

```text
列出当前目录下所有 md 和 txt 文件
```

程序会继续询问第二个问题，用于验证跨轮记忆：

```text
读取其中第一个文件，给我摘要
```

## 运行测试

```powershell
python -m unittest discover -s tests -v
```
