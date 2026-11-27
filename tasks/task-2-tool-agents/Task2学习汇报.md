# Task 2 学习汇报：工具调用与多步骤任务

## 一、Task 2 总览

Task 2 在 Task 1 的 ReAct 计算器 Agent 基础上继续升级 Agent 能力：

```text
Task 1：调用一个工具完成计算
    ↓
项目 1：调用检索工具获取外部信息
    ↓
项目 2：从多个工具中选择并执行操作
    ↓
项目 3：连续执行多步文件处理任务
```

三个项目虽然应用场景不同，但都使用以下基本流程：

```text
用户问题
→ System Prompt 或 Harness 规则
→ 模型/程序确定下一步
→ Python 工具执行
→ Observation 返回执行结果
→ 模型生成回答或下一步
```

本次学习的核心结论是：

> Agent 不是单独的模型，而是模型、Harness、工具、上下文和状态管理共同组成的系统。

---

# 第一大部分：代码和项目实践

## 1. 三个项目的共同代码框架

三个项目都包含几个共同部分：

### 1.1 模型配置

```python
MODEL = "qwen2.5:3b"
```

指定使用本地 Ollama 的 `qwen2.5:3b` 模型。

### 1.2 System Prompt

System Prompt 告诉模型它的角色、可用工具、输出格式和行为边界。例如：

```python
messages = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user", "content": question},
]
```

### 1.3 工具执行

模型只能提出 Action，真正读取文件、计算相似度、修改 JSON 或写文件的工作由 Python 完成。

### 1.4 Observation

Python 执行工具后，把真实结果回填到消息上下文。模型下一轮只能根据 Observation 继续回答或行动。

### 1.5 错误和步数控制

程序要处理模型格式错误、参数错误、工具执行错误，并设置最大步数，避免模型无限循环。

## 2. 项目一：本地 Markdown 问答 Agent

### 2.1 项目目标

让模型回答本地学习笔记中的问题，而不是只依靠模型自身知识。

示例问题：

```text
我的第二个 Agent 项目是什么？
```

### 2.2 主要代码

#### 读取 Markdown 文件

```python
notes = load_notes()
```

`load_notes()` 会递归扫描 `notes/` 目录下的 `.md` 文件，读取文件名和正文，形成笔记列表。

#### 切分段落

```python
for paragraph in re.split(r"\n\s*\n", note["content"]):
```

程序把整篇笔记按空行拆成多个段落，让检索结果更精确。

#### TF-IDF 和余弦相似度

```python
vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(1, 3))
matrix = vectorizer.fit_transform(corpus)
scores = cosine_similarity(matrix[-1], matrix[:-1]).ravel()
```

- TF-IDF：把问题和段落转换成文本特征向量；
- 余弦相似度：计算用户问题和每个段落的相似程度；
- 程序按分数排序，返回最相关的段落。

#### Action 解析

模型需要检索时输出：

```text
Action: search_notes
```

程序使用正则表达式识别这个 Action：

```python
match = re.search(r"Action:\s*search_notes\b", content, re.IGNORECASE)
```

匹配成功后，Python 执行检索工具。

#### Observation 回填

```python
messages.append({
    "role": "user",
    "content": f"Observation:\n{observation}\n请基于以上笔记回答原问题。",
})
```

搜索结果进入消息历史，模型下一轮根据真实笔记内容回答。

### 2.3 实际运行流程

```text
用户问题
→ 模型输出 Action: search_notes
→ Python 读取 Markdown 并计算相似度
→ 返回相关段落 Observation
→ 模型输出 Final Answer
```

### 2.4 学到的代码能力

- 递归读取本地文件；
- 文档分块；
- 基础文本检索；
- 将外部资料注入模型上下文；
- 让模型基于检索结果而不是猜测回答。

### 2.5 测试结果

项目一自动化测试 10 项全部通过，真实 Ollama 运行也成功回答了学习记录问题。

## 3. 项目二：本地待办管理 Agent

### 3.1 项目目标

让模型根据用户意图，从多个工具中选择一个，并传递正确参数。

### 3.2 四个工具

```python
add_todo(content, time)
list_todos()
update_todo(id, content=None, time=None, done=None)
delete_todo(id)
```

对应四类操作：

```text
新增、查看、修改、删除
```

### 3.3 模型输出 JSON Action

例如用户说：

```text
帮我新增一个明天下午 3 点学习 Agent 的待办
```

模型输出：

```json
{"action":"add_todo","content":"学习 Agent","time":"明天下午 3 点"}
```

Python 先解析 JSON，再校验：

- `action` 是否是已知工具；
- 必填字段是否存在；
- `id` 是否为整数；
- `content` 和 `time` 是否为文本；
- 是否存在多余字段。

### 3.4 JSON 持久化

待办数据保存为：

```json
[
  {
    "id": 1,
    "content": "学习 Agent",
    "time": "明天下午 3 点",
    "done": false
  }
]
```

Python 的 `json.loads()` 负责读取，`json.dumps()` 负责写回。

这意味着待办数据不会只存在内存中，程序关闭后再次运行仍然可以查看。

### 3.5 工具路由

```python
name = action.get("action")

if name == "add_todo":
    ...
elif name == "list_todos":
    ...
elif name == "update_todo":
    ...
elif name == "delete_todo":
    ...
```

这段代码就是工具路由：根据模型选择的工具名称，调用对应的 Python 函数。

### 3.6 实际验证

四种操作均已运行成功：

1. 新增待办；
2. 查询待办；
3. 修改编号 1 的待办；
4. 删除编号 1 的待办；
5. 删除后再次查询，显示当前没有待办事项。

自动化测试 9 项全部通过。

### 3.7 学到的代码能力

- JSON 数据读写；
- 多工具路由；
- 结构化参数解析；
- 参数类型校验；
- CRUD 操作；
- 本地状态持久化；
- 工具错误反馈。

## 4. 项目三：多步骤文件批处理 Agent

### 4.1 项目目标

完成一个复杂任务：

```text
找出工作区中所有 Markdown 文件里包含“Agent”的段落，
整理成学习总结并保存为新的 Markdown 文件。
```

### 4.2 版本 3.0：固定 Harness 流程

最终由 Python 固定控制可靠流程：

```text
Python 列出文件
→ Python 逐个读取文件
→ Python 逐个筛选“Agent”段落
→ 收集所有命中段落
→ 模型根据段落生成总结
→ Python 检查总结不为空
→ Python 写入输出文件
```

在 3.0 中，Python Harness 负责控制完整的文件处理顺序，模型只负责根据筛选结果生成总结。

### 4.3 版本 3.1：模型多轮规划

3.1 按照任务要求，让模型在每轮决定下一步 Action，Python 校验并执行一个工具，再把 Observation 放回对话：

```text
用户任务 → 模型输出一个 JSON Action → Python 校验并执行
→ Observation 回填 messages → 模型根据结果决定下一步
→ 重复直到写入总结并确认完成，或达到最大步数
```

模型可依次选择 `list_files`、`read_file`、`filter_paragraphs` 和 `write_summary`。Harness 限制每轮只能执行一个合法 Action，并拒绝路径越界、错误参数、空总结和覆盖已有文件；只有成功写入总结后才接受 `finish`。

运行 3.0 固定流程版：

```powershell
python main.py
```

运行 3.1 模型规划版：

```powershell
python main_agent.py
```

### 4.4 文件安全控制

项目使用 `_safe_child()` 限制路径：

- 只能读取 `agent_workspace` 下的直接 Markdown 文件；
- 只能写入 `output` 目录；
- 拒绝 `..` 路径穿越；
- 不覆盖已经存在的输出文件。

### 4.5 实际运行结果

```text
list_files：找到 notes.md
read_file：读取 162 个字符
filter_paragraphs：命中 3 个段落
模型生成总结
write_summary：写入 agent-summary-2.md（234 字节）
```

生成的文件已经打开确认，内容是 Agent、Harness、工具、Observation 和 ReAct 的学习总结。

3.0 自动化测试 6 项通过，真实 Ollama 运行成功。3.1 另有针对多轮 Action、Observation 回填、格式错误和完成条件的自动化测试。

### 4.6 学到的代码能力

- 多步骤任务拆解；
- 跨步骤保存中间结果；
- 由 Harness 控制可靠流程；
- 模型只负责适合语言模型的总结工作；
- 路径限制和覆盖保护；
- 将确定性步骤交给程序控制，将语言总结交给模型完成。
- 对比固定流程与模型规划流程，理解多轮 ReAct 工具调用。

---

# 第二大部分：对应书本知识

书籍：《深入理解 AI Agent：设计原理与工程实践》

## 5. 第 1 章：AI Agent 基础

### 5.1 1.1 现代 Agent = LLM + Harness + 工具

书中的核心公式可以对应到本次代码：

```text
LLM：理解问题、决定动作、生成语言
Harness：Python 主循环、消息管理、错误处理、状态控制
工具：检索 Markdown、操作 JSON、读取和写入文件
```

项目一中的 `react_agent()`、项目二中的 `react_todo_agent()`、项目三中的 `run_agent()` 都承担 Harness 的职责。

### 5.2 1.1.2 工具：Agent 的手脚

工具让模型从“只输出文字”变成“可以对外部系统产生影响”：

```text
search_notes       获取本地资料
add_todo           新增待办
update_todo        修改状态
write_summary      生成文件
```

模型不能伪造工具结果，必须由 Python 实际执行后返回 Observation。

### 5.3 1.1.5 ReAct 循环

三个项目都实践了：

```text
Reasoning/判断
→ Action
→ Observation
→ 下一步或 Final Answer
```

项目三进一步说明：ReAct 的可靠性不应只依赖模型，关键流程需要 Harness 约束。

### 5.4 1.2 Harness 框架

书中 Harness 是模型之外的控制层。本次项目中，Harness 负责：

- 控制循环；
- 维护 messages；
- 解析输出协议；
- 调用工具；
- 回填 Observation；
- 设置最大步数；
- 处理异常；
- 限制文件访问范围。

项目三的两个版本共同体现 Harness 的价值：3.0 由程序控制流程；3.1 允许模型逐步规划，但程序仍校验 Action、执行工具并限制权限。

## 6. 第 2 章：模型工作方式与 Agent 状态

### 6.1 2.2 Agent 如何调用模型

代码通过：

```python
ollama.chat(model=MODEL, messages=messages, stream=False)
```

向模型发送带有 `system`、`user`、`assistant` 内容的消息序列。模型的每一轮输出都依赖此前的上下文。

### 6.2 2.4 系统提示词

System Prompt 规定角色和输出协议：

- 项目一：涉及学习记录必须先搜索；
- 项目二：只能选择规定的待办工具并输出 JSON；
- 项目三：总结必须基于筛选出来的段落。

这体现了书中关于系统提示词结构、行为约束和输出格式的内容。

### 6.3 2.6 Agent 状态管理

项目二的待办状态保存在 JSON 中：

```text
新增 → JSON 增加记录
修改 → JSON 更新记录
删除 → JSON 移除记录
```

项目三的中间状态包括：

- 已经列出的文件；
- 已读取的文件；
- 已筛选的文件；
- 已收集的匹配段落；
- 是否已经成功写入输出。

这说明 Agent 的状态不只在模型文本里，也应该由程序显式保存和校验。

## 7. 第 3 章：用户与知识、RAG

### 7.1 3.2 RAG：给 Agent 装上知识获取能力

项目一是本地 RAG 的简化版本：

```text
本地 Markdown 笔记
→ 分块
→ TF-IDF 检索
→ 相关段落进入上下文
→ 模型回答
```

### 7.2 3.2.1 文档分块

项目一和项目三都按空行切分 Markdown 段落。分块的目的，是让系统返回更精确、更小的知识片段，而不是把整本文件全部塞给模型。

### 7.3 3.2.3 稀疏检索

项目一采用字符级 TF-IDF，属于轻量的稀疏检索基线。它适合学习检索流程，但不等同于语义向量检索。

## 8. 第 4 章：工具

### 8.1 4.1 工具分类

三个项目使用了不同类型的工具：

| 工具类型 | 本次代码例子 |
|---|---|
| 信息获取工具 | `search_notes`、`read_file` |
| 状态操作工具 | `add_todo`、`update_todo`、`delete_todo` |
| 状态查询工具 | `list_todos`、`filter_paragraphs` |
| 输出工具 | `write_summary` |

### 8.2 4.2 工具调用通用原理

项目二最清楚地体现了工具调用的完整链路：

```text
用户意图
→ 工具选择
→ 参数生成
→ JSON 解析
→ 参数校验
→ Python 执行
→ 结果反馈
```

### 8.3 4.2.4 参数验证

项目二拒绝以下错误：

- 未知工具；
- 缺少必填字段；
- `id` 不是整数；
- 文本字段不是字符串；
- 工具携带不允许的额外字段。

项目三拒绝路径穿越、空总结和覆盖已有文件。这些都是工具安全边界。

### 8.4 4.2.5 工具结果表达

工具不直接替模型说话，而是返回结构化或清晰的结果文本，例如：

```text
已新增待办：编号 1，内容“学习 Agent”，时间“明天下午 3 点”。
```

然后模型再把工具结果组织成用户能理解的回答。

## 9. 书本理论和项目代码的对应表

| 书本章节 | 理论内容 | 对应项目代码 |
|---|---|---|
| 第 1 章 1.1 | LLM + Harness + 工具 | 三个项目的主循环和工具函数 |
| 第 1 章 1.1.5 | ReAct 循环 | Action、Observation、Final Answer |
| 第 1 章 1.2 | Harness 控制层 | `react_agent()`、`react_todo_agent()`、`run_agent()` |
| 第 2 章 2.2 | 消息和模型调用 | `ollama.chat(..., messages=messages)` |
| 第 2 章 2.4 | 系统提示词 | 三个项目的 `SYSTEM_PROMPT` 或总结 Prompt |
| 第 2 章 2.6 | 状态管理 | `todos.json`、项目三的匹配段落和处理状态 |
| 第 3 章 3.2 | RAG 和知识获取 | Markdown 检索 Agent |
| 第 3 章 3.2.1 | 文档分块 | 按空行切分 Markdown 段落 |
| 第 3 章 3.2.3 | 稀疏检索 | TF-IDF 和余弦相似度 |
| 第 4 章 4.1 | 工具分类 | 搜索、待办、文件读写工具 |
| 第 4 章 4.2 | 工具调用原理 | JSON Action 和工具路由 |
| 第 4 章 4.2.4 | 参数验证 | 待办字段校验、路径校验 |
| 第 4 章 4.2.5 | 工具结果 | Observation 和执行反馈 |

## 10. 问题复盘和工程认识

项目三说明了一个重要工程原则：

> Prompt 是行为指导，关键流程、权限、参数和状态必须由 Harness 明确管理。

当前方案让 Python 固定执行确定性的文件流程，把模型放在最适合它的环节：理解语言和整理总结。

## 11. 汇报结论

本周通过三个递进项目，我完成了从“工具调用基础”到“检索、工具路由和多步骤处理”的学习：

```text
项目 1：Agent 会查资料
项目 2：Agent 会选择工具并做事
项目 3：Harness 能控制 Agent 完成多步任务
```

最终理解是：

```text
模型负责理解和决策
工具负责真实执行
Observation 负责反馈事实
Harness 负责可靠性和边界
```

## 12. 验证结果

- 项目 1：10 项自动化测试通过，真实 Ollama 问答通过；
- 项目 2：9 项自动化测试通过，新增/查看/修改/删除均验证成功；
- 项目 3：6 项自动化测试通过，成功生成 `agent-summary-2.md`；
- 三个项目均有独立 README、RESULTS 和测试代码；
- Task 2 代码已提交并推送到分支 `codex/task-2-tool-agents`，提交为 `3ec2a6c`；
- GitHub Pull Request 尚待手动登录后创建。
