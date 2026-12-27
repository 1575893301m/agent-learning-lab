# Task 3 学习汇报：短期记忆与错误重试 Agent

# 第一大部分：代码理解与项目实践

## 一、任务概述

本次任务是在前面 ReAct Agent 的基础上，给 Agent 增加短期记忆和错误恢复能力。

项目名称：本地文档整理 Agent

主要工具：

- `list_dir`：列出目录中的 `.md` 和 `.txt` 文件；
- `read_file`：读取文本文件的前 300 个字符。

本次没有使用 LangChain、AutoGen 等 Agent 框架，而是手写了模型调用、Prompt、JSON 解析、工具调度、记忆管理和重试逻辑。

## 二、本次新增的核心能力

### 1. 短期记忆

程序使用：

```python
self.memory = []
```

保存每一轮完整的：

```text
Thought：模型的判断
Action：模型请求调用的工具
Observation：Python 工具执行结果
```

下一次调用同一个 `DocumentAgent` 对象时，程序会把这些历史重新放入 Prompt，因此模型可以理解“其中第一个文件”这类依赖前文的问题。

需要说明：`self.memory` 是短期记忆，只存在于当前 Python 程序运行期间。程序关闭后，内存列表会消失，因为它没有写入文件或数据库。

### 2. JSON 格式错误重试

模型必须输出结构化 JSON：

```json
{
  "thought": "需要列出目录文件",
  "action": {
    "name": "list_dir",
    "args": {"folder_path": "."}
  }
}
```

如果模型输出普通文字或不完整 JSON，`parse_llm_output()` 会解析失败，程序会在当前步骤内重新请求模型，最多重试 3 次。

### 3. 工具错误反馈

如果模型请求读取不存在的文件，工具返回：

```text
【错误】文件不存在：missing.md
```

这个错误会被保存为 Observation，并放入下一轮 Prompt，使模型知道上一步失败了，而不是让程序直接崩溃。

## 三、整体运行流程

```text
用户输入问题
    ↓
DocumentAgent.run()
    ↓
build_prompt()：加入工具说明、历史记忆和当前问题
    ↓
call_ollama()：调用本地 Qwen 模型
    ↓
parse_llm_output()：解析 JSON
    ↓
模型选择工具或 finish
    ↓
Python 执行 list_dir/read_file
    ↓
生成 Observation
    ↓
_record() 保存 Thought/Action/Observation
    ↓
继续下一轮或返回最终答案
```

## 四、核心代码理解

### 1. 工具函数

`list_dir()` 负责：

1. 把输入路径转换为绝对路径；
2. 检查路径是否存在；
3. 检查路径是否为目录；
4. 遍历目录；
5. 只保留 `.md` 和 `.txt` 文件；
6. 将结果作为字符串返回。

`read_file()` 负责：

1. 检查文件是否存在；
2. 检查路径是否为文件；
3. 使用 UTF-8 读取文件；
4. 截取前 300 个字符；
5. 将内容或错误作为字符串返回。

### 2. 工具注册表

```python
TOOL_REGISTRY = {
    "list_dir": {"func": list_dir, "desc": "..."},
    "read_file": {"func": read_file, "desc": "..."},
}
```

它建立了：

```text
工具名称 → Python 函数 → 工具说明
```

模型输出工具名后，Python 根据注册表找到对应函数并执行。模型只负责提出调用请求，真正访问文件的是 Python。

### 3. Prompt 构造

Task 3 使用 Ollama 的 Generate API，因此没有像前面项目那样把 `system`、`user` 分成多个 message，而是由 `build_prompt()` 拼成一个完整 Prompt，包含：

- Agent 身份；
- 可用工具及参数；
- JSON 输出规则；
- 历史短期记忆；
- 当前用户问题。

因此，Task 3 不是没有 System Prompt，而是把 System Prompt 内容直接写进了完整 Prompt。

### 4. 主循环 `run()`

`run()` 是整个 Agent 的控制中心：

```text
请求模型
→ 解析 JSON
→ 格式错误则重试
→ 判断是否 finish
→ 如果是工具则执行
→ 保存 Observation
→ 进入下一轮
```

`MAX_STEPS = 8` 限制一次任务最多执行 8 步，防止模型无限循环。

`MAX_RETRY = 3` 限制同一步骤的 JSON 格式重试次数。

## 五、实际运行示例

### 第一个问题

用户输入：

```text
列出当前目录下所有 md 和 txt 文件
```

模型输出：

```json
{
  "name": "list_dir",
  "args": {"folder_path": "."}
}
```

Python 执行后得到：

```text
AGENT学习第3次.md
README.md
requirements.txt
```

### 第二个问题

用户输入：

```text
读取其中第一个文件，给我摘要
```

程序从 `self.memory` 中找到之前的文件列表，模型因此知道第一个文件是：

```text
AGENT学习第3次.md
```

随后模型调用 `read_file`，Python 返回文件片段，最终生成摘要。

这证明了短期记忆生效：第二个问题依赖第一个问题的结果，但用户没有重复提供文件名。

## 六、运行中遇到的问题和解决方法

### 问题 1：Ollama 连接失败

错误：

```text
ConnectionRefusedError: [WinError 10061]
```

原因是 Ollama 服务没有正常监听 `127.0.0.1:11434`。

解决方法：确认 Ollama 已运行，并检查：

```powershell
ollama list
```

### 问题 2：模型重复调用同一个工具

模型可能连续输出：

```text
list_dir(".")
list_dir(".")
list_dir(".")
```

解决方法：Harness 比较当前 Action 和上一轮 Action。重复时不再真正执行工具，而是返回提示；继续重复时触发保底逻辑，避免耗尽最大步骤数。

### 问题 3：模型没有主动生成摘要

读取文件成功后，模型有时继续调用 `read_file`，没有输出 `finish`。

解决方法：在重复读取达到阈值时，Python 根据已经读取到的文件片段生成简短保底摘要，确保任务能够完成。

这说明：

> Prompt 可以指导模型，但不能完全替代 Harness 的流程控制和异常保护。

## 七、测试结果

自动化测试共 9 项，全部通过：

```text
Ran 9 tests
OK
```

测试覆盖：

- 工具正常读取；
- 路径不存在和文件不存在；
- 普通 JSON 和代码块 JSON；
- 非法 JSON 解析；
- 短期记忆跨轮使用；
- JSON 自动重试；
- 工具错误回传模型；
- 重复 Action 检测；
- 重复调用后的保底结果。

# 第二大部分：对应书本知识

## 八、对应书本理论

### 第 1 章：AI Agent 基础

- `LLM + Harness + 工具`；
- ReAct：Thought → Action → Observation；
- Harness 控制循环、步骤和异常。

对应代码：`DocumentAgent.run()`、工具函数和 `TOOL_REGISTRY`。

### 第 2 章：模型交互与 Agent 状态

- Prompt 设计；
- 模型输入输出；
- Agent 状态管理；
- 短期记忆。

对应代码：`build_prompt()`、`call_ollama()`、`self.memory`、`_record()`。

### 第 4 章：工具调用

- 工具注册；
- 参数传递；
- JSON Action；
- 工具结果和错误反馈；
- 参数与格式校验。

对应代码：`TOOL_REGISTRY`、`parse_llm_output()`、`list_dir()`、`read_file()`。

本次任务不主要对应第 3 章 RAG，因为项目没有做 TF-IDF、向量化或知识库检索。

## 九、Task 2 与 Task 3 的区别

```text
Task 2：主要管理一次任务中的消息上下文
Task 3：显式保存跨轮的 Thought/Action/Observation 短期记忆
```

Task 3 还新增：

- JSON 格式自动重试；
- 工具异常反馈；
- 重复 Action 防护；
- 最大步骤控制；
- 保底摘要。

但 Task 3 的 `self.memory` 仍不是永久记忆。程序关闭后它会消失；如果要永久保存，需要写入 JSON、数据库或其他存储系统。

## 十、汇报结论

本次任务完成了一个不依赖 Agent 框架的本地文档 Agent，实现了：

1. 基于 ReAct 的多轮工具调用；
2. Thought、Action、Observation 全链路短期记忆；
3. 模型 JSON 格式错误自动重试；
4. 工具异常作为 Observation 反馈；
5. 重复 Action 检测和最大步骤保护；
6. 连续问题中使用前一轮结果；
7. 读取文件并生成摘要。

一句话总结：

> Task 3 是在前面 Agent 框架上增加“记住之前发生了什么”和“出错后能够重试或恢复”的能力，让 Agent 从一次性工具调用程序变成具备短期状态和错误处理能力的连续工作系统。
