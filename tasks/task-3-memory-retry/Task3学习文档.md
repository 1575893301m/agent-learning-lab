# Task 3 学习文档：短期记忆与错误重试 Agent

## 1. 本次任务学什么

Task 3 在前面 ReAct Agent 的基础上增加两个核心能力：

1. **短期记忆**：保存每一轮的 `Thought`、`Action` 和 `Observation`，让同一个 Agent 在连续问题之间使用之前的信息。
2. **错误重试**：模型输出非法 JSON 时自动重试；工具执行出错时，把错误作为 Observation 反馈给模型。

本项目没有使用 LangChain、AutoGen 等 Agent 框架，而是手写了：

- Prompt 构造；
- 模型调用；
- JSON 解析；
- 工具注册和路由；
- ReAct 循环；
- 记忆管理；
- 重试和异常处理。

代码文件是：

```text
main.py
```

## 2. 先记住整体流程

```text
用户输入问题
    ↓
DocumentAgent.run()
    ↓
build_prompt()：组合工具说明、历史记忆和当前问题
    ↓
call_ollama()：请求本地模型
    ↓
parse_llm_output()：解析 JSON
    ↓
模型选择工具或 finish
    ↓
Python 执行工具
    ↓
生成 Observation
    ↓
_record()：保存 Thought/Action/Observation
    ↓
下一轮继续，或返回最终答案
```

## 3. 和 Task 2 的区别

Task 2 主要是：

```text
模型选择工具 → Python 执行 → Observation → 最终回答
```

Task 3 是：

```text
模型选择工具
→ Python 执行
→ 保存完整轨迹
→ 下一次问题继续使用历史
→ JSON 错误自动重试
→ 工具错误反馈给模型
```

需要区分三个概念：

| 对象 | 作用 |
|---|---|
| `messages` | 当前一次模型调用的消息上下文 |
| `self.memory` | Task 3 主动保存的 Thought/Action/Observation 轨迹 |
| `todos.json` 等文件 | 业务数据的持久化存储 |

`self.memory` 是短期记忆：程序运行期间有效，程序关闭后会消失，因为它只是内存中的 Python 列表。

## 4. 工具一：`list_dir()`

```python
def list_dir(folder_path: str) -> str:
    # 定义 list_dir 工具；输入目录路径字符串，返回字符串。
    try:
        # 文件系统操作可能出错，所以使用异常保护。
        path = Path(folder_path).expanduser().resolve()
        # 把字符串转换成 Path，并转换为绝对路径。

        if not path.exists():
            # 如果路径不存在，返回错误 Observation。
            return f"【错误】路径不存在：{folder_path}"

        if not path.is_dir():
            # 如果路径存在但不是文件夹，也返回错误 Observation。
            return f"【错误】不是目录：{folder_path}"

        files = sorted(
            item.name for item in path.iterdir()
            if item.is_file() and item.suffix.lower() in {".txt", ".md"}
        )
        # 遍历目录，只保留普通的 .txt 和 .md 文件，并按名称排序。

        return f"目录 {path} 内文本文件：{files}"
        # 返回文件列表，返回值会被当成 Observation。
    except Exception as error:
        # 任何异常都转换成文本，不让程序直接崩溃。
        return f"【工具异常】list_dir 执行失败：{error}"
```

模型可能输出：

```json
{
  "name": "list_dir",
  "args": {"folder_path": "."}
}
```

这只是模型提出请求，真正访问目录的是 Python 函数。

## 5. 工具二：`read_file()`

```python
def read_file(file_path: str) -> str:
    # 定义读取文件工具，参数是文件路径。
    try:
        path = Path(file_path).expanduser().resolve()
        # 把输入路径转换为绝对路径。

        if not path.exists():
            return f"【错误】文件不存在：{file_path}"

        if not path.is_file():
            return f"【错误】不是文件：{file_path}"

        content = path.read_text(encoding="utf-8")
        # 使用 UTF-8 读取文件全文。

        return f"文件 {path} 片段内容：\n{content[:MAX_FILE_PREVIEW]}"
        # 只返回前 300 个字符，避免一次传给模型太多内容。
    except Exception as error:
        return f"【工具异常】read_file 执行失败：{error}"
```

如果文件不存在，返回：

```text
【错误】文件不存在：missing.md
```

这个错误不会直接终止 Agent，而会作为 Observation 进入下一轮 Prompt。

## 6. 工具注册表：`TOOL_REGISTRY`

```python
TOOL_REGISTRY = {
    "list_dir": {
        "func": list_dir,
        "desc": "列出目录下的 txt/md 文件，参数：folder_path（字符串）",
    },
    "read_file": {
        "func": read_file,
        "desc": "读取文本文件前 300 个字符，参数：file_path（字符串）",
    },
}
```

它是一个字典，作用是建立：

```text
工具名称 → Python 函数 + 工具说明
```

当模型输出：

```text
name = "list_dir"
```

程序就可以查找：

```python
tool = TOOL_REGISTRY.get(name)
```

然后执行：

```python
tool["func"](**args)
```

如果：

```python
args = {"folder_path": "."}
```

那么它等价于：

```python
list_dir(folder_path=".")
```

## 7. 调用 Ollama：`call_ollama()`

```python
def call_ollama(prompt: str) -> str:
    # 接收完整 Prompt，返回模型生成的文本。
    response = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL_NAME,
            "prompt": prompt,
            "stream": False,
        },
        timeout=120,
    )
    # 通过 HTTP POST 请求本地 Ollama API。

    response.raise_for_status()
    # 如果 HTTP 请求失败，就抛出异常。

    payload = response.json()
    # 把 Ollama 返回的 JSON 转换成 Python 字典。

    if not isinstance(payload.get("response"), str):
        raise ValueError("Ollama 响应缺少 response 文本")
        # 没有 response 字段时，说明返回格式不符合预期。

    return payload["response"]
    # 只返回模型生成的文本。
```

## 8. JSON 解析：`parse_llm_output()`

模型必须输出这样的结构：

```json
{
  "thought": "需要列出目录文件",
  "action": {
    "name": "list_dir",
    "args": {"folder_path": "."}
  }
}
```

解析函数会检查：

1. 是否是合法 JSON；
2. 顶层是否是字典；
3. 是否有字符串类型的 `thought`；
4. 是否有字典类型的 `action`；
5. `action.name` 是否是字符串；
6. `action.args` 是否是字典。

如果解析失败：

```text
LLM 输出格式错误，重试 1/3
```

程序最多重试 `MAX_RETRY = 3` 次。

## 9. 短期记忆：`self.memory`

初始化：

```python
class DocumentAgent:
    def __init__(self, max_steps=MAX_STEPS, max_retry=MAX_RETRY):
        self.memory = []
        self.max_steps = max_steps
        self.max_retry = max_retry
```

`self.memory` 一开始是空列表：

```python
[]
```

每轮结束后，`_record()` 保存：

```python
{
    "thought": "需要列出文件",
    "action": {
        "name": "list_dir",
        "args": {"folder_path": "."}
    },
    "observation": "找到 README.md 和 AGENT学习第3次.md"
}
```

多轮之后：

```python
self.memory = [
    {"thought": "...", "action": {...}, "observation": "..."},
    {"thought": "...", "action": {...}, "observation": "..."},
]
```

这就是 Agent 的短期工作记忆。

## 10. `build_prompt()` 如何使用记忆

`build_prompt()` 会把三类信息组合起来：

```text
工具说明
历史短期记忆
当前用户问题
```

例如第一轮之后，第二轮 Prompt 中会出现：

```text
历史短期记忆：
Thought: 获取文件列表
Action: {"name":"list_dir","args":{"folder_path":"."}}
Observation: 找到 AGENT学习第3次.md、README.md、requirements.txt

用户当前请求：
读取其中第一个文件，给我摘要
```

模型因此能把“其中第一个文件”理解为 `AGENT学习第3次.md`。

注意：这是短期记忆。程序关闭后，`self.memory` 会消失，因为它没有写入文件或数据库。

## 11. `run()` 主循环

`run()` 是整个 Agent 的总控制器：

```text
请求模型
→ 解析 JSON
→ JSON 错误则重试
→ 判断 finish 还是工具
→ 执行工具
→ 得到 Observation
→ 保存 memory
→ 进入下一轮
```

核心伪代码：

```python
for step in range(self.max_steps):
    prompt = self.build_prompt(user_query)
    raw = call_ollama(prompt)
    parsed = parse_llm_output(raw)

    if parsed 无效:
        重试

    if action.name == "finish":
        返回最终答案

    执行工具
    保存 Observation
    进入下一轮
```

### `finish` 分支

模型输出：

```json
{
  "name": "finish",
  "args": {"result": "当前目录下有三个文本文件"}
}
```

程序取出 `result`，保存最后一轮记忆，然后返回最终答案。

### 工具分支

模型输出工具 Action 后：

```python
tool = TOOL_REGISTRY.get(name)
observation = tool["func"](**args)
self._record(thought, action, observation)
```

这就是：

```text
模型决定 → Python 执行 → Observation → 保存历史
```

## 12. 错误处理和重复 Action

### JSON 格式错误

```text
模型输出普通句子
→ parse_llm_output() 返回 None
→ 程序重试
→ 达到次数仍失败则任务失败
```

### 工具错误

```text
模型请求读取 missing.md
→ read_file() 返回“文件不存在”
→ 错误保存到 memory
→ 下一轮 Prompt 告诉模型这个错误
```

### 重复 Action

如果模型反复输出相同工具和参数：

```text
list_dir(".")
list_dir(".")
list_dir(".")
```

Harness 会：

1. 第一次正常执行；
2. 第二次返回“已经执行过”的提示；
3. 继续重复时触发保底逻辑；
4. 避免无限循环耗尽最大步骤数。

## 13. 实际运行示例

第一个问题：

```text
列出当前目录下所有 md 和 txt 文件
```

典型流程：

```text
模型输出 list_dir
→ Python 列出 AGENT学习第3次.md、README.md、requirements.txt
→ Observation 保存到 memory
→ 模型输出 finish
```

第二个问题：

```text
读取其中第一个文件，给我摘要
```

典型流程：

```text
build_prompt() 读取之前的 memory
→ 模型知道第一个文件名
→ 模型输出 read_file
→ Python 返回文件片段
→ 模型输出摘要或触发保底摘要
```

## 14. 理论知识对应

### ReAct

```text
Thought：判断下一步
Action：请求工具
Observation：工具结果
```

### 短期记忆

保存当前 Agent 工作过程中的历史轨迹，使后续问题可以引用前面的结果。

### 错误恢复

错误不是直接让程序崩溃，而是转成模型能理解的 Observation，让模型有机会修正。

### Harness

Harness 负责：

- 调用模型；
- 解析 JSON；
- 执行工具；
- 保存记忆；
- 控制重试次数；
- 限制最大步骤；
- 防止重复调用。

## 15. 学习检查题

1. `self.memory` 保存的是什么？
2. 为什么程序关闭后 `self.memory` 会消失？
3. `messages` 和 `self.memory` 有什么区别？
4. 模型输出 Action 后，真正执行工具的是谁？
5. JSON 解析失败时，程序为什么要重试？
6. 工具读取不存在的文件时，为什么不直接让程序崩溃？
7. `list_dir()` 和 `read_file()` 分别负责什么？
8. `finish` 为什么不是普通工具？
9. `MAX_STEPS` 和 `MAX_RETRY` 分别限制什么？
10. 为什么需要重复 Action 防护？

## 16. 一句话总结

> Task 3 是在 ReAct Agent 上增加短期工作记忆和错误恢复能力：模型负责判断，Python 负责执行、记录、重试和安全控制。
