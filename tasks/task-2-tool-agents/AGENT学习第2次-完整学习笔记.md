# Agent 学习第 2 次：工具调用升级

## 一、学习目标

Task 2 在 Task 1 的 ReAct 计算器 Agent 基础上逐级增加能力：

```text
调用一个工具
→ 检索外部资料
→ 从多个工具中选择并执行
→ 连续执行多步任务并保存中间结果
```

三个项目虽然应用场景不同，但都围绕同一个核心：

```text
用户问题 → 模型决策 → Python 工具执行 → Observation → 最终回答
```

## 二、共同理论

### 1. ReAct

ReAct 是 Reasoning and Acting 的缩写。模型根据上下文决定下一步 Action，程序执行 Action，再把结果作为 Observation 返回。

### 2. Harness

Harness 是连接模型、工具、消息和循环控制的程序。它负责：

- 接收用户问题；
- 组装 System Prompt 和 messages；
- 调用模型；
- 解析模型输出；
- 调用 Python 工具；
- 回填 Observation；
- 判断任务是否结束；
- 限制最大步骤并处理错误。

### 3. 三个项目的本质递进

| 项目 | 核心能力 | 任务性质 |
|---|---|---|
| 项目 1：Markdown 问答 | 检索外部知识 | 获取信息 |
| 项目 2：待办管理 | 多工具路由和参数解析 | 执行操作、改变状态 |
| 项目 3：文件批处理 | 多步骤流程和中间结果管理 | 连续完成复杂任务 |

## 三、项目 1：本地 Markdown 问答 Agent

### 1. 学习目标

让模型不再只依赖自身记忆，而是先检索本地 Markdown 笔记，再根据检索结果回答。这是一个简化版 RAG（检索增强生成）流程。

### 2. 运行流程

```text
用户问题
→ System Prompt 要求个人记录必须先检索
→ 模型输出 Action: search_notes
→ Python 读取 Markdown 文件
→ 按空行切分段落
→ 用字符级 TF-IDF 和余弦相似度排序
→ 相关段落作为 Observation 回填
→ 模型输出 Final Answer
```

例如输入：

```text
我的第二个 Agent 项目是什么？
```

模型先输出：

```text
Action: search_notes
```

Python 执行：

```python
results = search_relevant_notes(question, notes)
```

检索结果类似：

```text
文件：learning-log.md
Task 2 的第一个项目是本地 Markdown 笔记问答 Agent。
```

程序把结果放入：

```text
Observation:
文件：learning-log.md
Task 2 的第一个项目是本地 Markdown 笔记问答 Agent。
请基于以上笔记回答原问题。
```

模型再生成最终答案。

### 3. 模型和工具分工

- 模型：判断是否需要检索，并组织自然语言答案；
- `load_notes()`：读取本地 Markdown；
- `search_relevant_notes()`：计算文本相关性；
- Observation：把检索到的事实交还模型；
- Harness：维护消息、解析 Action 和 Final Answer。

模型没有直接读取文件，也没有计算 TF-IDF；这些由 Python 完成。

### 4. 理论对应

- 第 1 章：Agent = LLM + Harness + 工具，ReAct 循环；
- 第 3 章：用户与知识；
- 第 3.2 节：RAG 和知识获取；
- 第 3.2.1 节：文档分块；
- 第 3.2.3 节：稀疏检索思想。

### 5. 实际结果

项目 1 自动化测试 10 项全部通过。真实 Ollama 测试中，模型先调用 `search_notes`，再基于笔记返回正确答案。

## 四、项目 2：本地待办管理 Agent

### 1. 学习目标

从“只有一个检索工具”升级到“根据用户意图从多个工具中选择一个，并正确传递参数”。

### 2. 工具集合

```text
add_todo(content, time)       新增待办
list_todos()                  查看待办
update_todo(id, ...)          修改待办
delete_todo(id)               删除待办
```

数据保存在：

```text
data/todos.json
```

### 3. 运行流程

用户输入：

```text
帮我新增一个明天下午 3 点学习 Agent 的待办
```

模型输出结构化 JSON：

```json
{"action":"add_todo","content":"学习 Agent","time":"明天下午 3 点"}
```

Python 完成：

```text
解析 JSON
→ 校验 action、字段和参数类型
→ 调用 add_todo()
→ 写入 todos.json
→ 返回工具执行结果
→ 模型生成最终确认
```

四种实际操作均已验证：新增、查看、修改、删除。删除后再次查看显示当前没有待办事项，证明 JSON 状态确实发生了变化。

### 4. JSON 数据

一个待办对象类似：

```json
{
  "id": 1,
  "content": "学习 Agent",
  "time": "明天下午 3 点",
  "done": false
}
```

JSON 在这里充当简单的本地持久化存储：程序结束后，待办仍然可以被读取。

### 5. 关键理论

- Tool Calling：模型调用外部工具；
- Tool Routing：根据意图选择工具；
- 结构化参数解析；
- 参数类型和必填字段校验；
- CRUD：Create、Read、Update、Delete；
- 状态管理和 JSON 持久化。

对应书中：第 1 章、第 4 章工具调用与执行，以及第 2.6 节 Agent 状态管理。

### 6. 实际结果

项目 2 自动化测试 9 项全部通过。Ollama 交互中，新增、查看、修改、删除均成功。

## 五、项目 3：多步骤文件批处理 Agent

### 1. 原始目标

扫描工作区 Markdown 文件，找出包含“Agent”的段落，整理为学习总结并写入新的 Markdown 文件。

### 2. 最初遇到的问题

模型曾经出现：

- 跳过 `read_file`，直接调用 `filter_paragraphs`；
- 一次输出多个 JSON Action；
- 添加没有定义的 `action_id`；
- 提交空的 `content`；
- 重复列文件、重复写入；
- 最后不断重试并超过最大步骤限制。

### 3. 每次问题的处理思路

#### 问题一：模型跳步

第一次思路是在 Harness 中增加状态检查，要求按 `list → read → filter → write` 顺序。结果是程序可以拒绝错误，但错误之后仍让模型决定下一步，因此模型继续跳步。

#### 问题二：一次输出多个 JSON

第二次启用 Ollama 的 `format="json"`，并加强“一轮只能调用一个工具”的提示。结果是 JSON 语法正确了，但模型仍可能选择错误工具、跳过步骤或传空参数。

#### 问题三：增加最大步数

第三次把最大步数从 8 提高到 16。结果只是让错误循环持续更久，没有解决根因。

#### 最终解决方案

把流程控制权从模型移回 Python Harness：

```text
Python 列出文件
→ Python 逐个读取文件
→ Python 逐个筛选段落
→ 收集全部命中段落
→ 模型只负责生成总结
→ Python 校验总结非空
→ Python 写入输出文件
```

这样模型不再负责生成工具 JSON，因此不能跳步、批量伪调用或提交空写入内容；模型仍然参与真正需要语言理解的“整理总结”。

### 4. 安全边界

- 只读取项目自己的 `agent_workspace`；
- 只写入项目自己的 `output`；
- 拒绝路径穿越；
- 不覆盖已有输出文件；
- 根据文件数量检查最大步骤限制。

### 5. 实际运行结果

实际轨迹：

```text
list_files：找到 notes.md
read_file：读取 162 个字符
filter_paragraphs：命中 3 个段落
模型生成总结
write_summary：写入 agent-summary-2.md（234 字节）
```

生成文件内容已打开确认，内容是 Agent、Harness、工具、Observation 和 ReAct 的学习片段总结。

项目 3 自动化测试 6 项全部通过，真实 Ollama 运行也已成功。

## 六、三个项目的差异

共同 Harness：

```text
问题 → 模型/程序决策 → 工具 → Observation → 结果
```

最主要区别：

```text
项目 1：查资料
项目 2：选择工具并修改状态
项目 3：连续执行多步流程
```

由此带来的实现差异：

| 方面 | 项目 1 | 项目 2 | 项目 3 |
|---|---|---|---|
| 工具数量 | 单一检索工具 | 四个待办工具 | 多个文件处理步骤 |
| 数据 | Markdown 文本 | JSON 待办对象 | Markdown 文件和输出文件 |
| 结果 | 相关段落 | 操作反馈 | 总结文件 |
| 状态 | 基本只读 | 持久化并变化 | 跨步骤累积 |
| 重点 | RAG/检索 | 工具路由/参数 | 多步骤控制/状态 |

## 七、Task 2 总结

1. Agent 不是模型本身，而是模型、Harness、工具、上下文和状态的组合。
2. 模型负责理解和决策，Python 工具负责真实执行。
3. Observation 是工具返回给模型的事实依据。
4. 项目 1 学会让 Agent 获取外部知识。
5. 项目 2 学会让 Agent 从多个工具中选择操作并修改状态。
6. 项目 3 学会让 Harness 管理多步骤任务，避免把可靠性完全交给小模型。
7. Prompt 可以指导模型，但关键流程、权限和数据安全必须由程序控制。

## 八、统一验证命令

每个项目都在自己的目录下运行：

```powershell
python -m unittest discover -s tests -v
python main.py
```

Task 2 的三个项目已经完成代码实现、自动化测试和真实运行验证；剩余工作是 GitHub PR 和最终版本记录。
