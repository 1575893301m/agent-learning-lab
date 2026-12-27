# Task 1：ReAct 基础学习笔记

## 1. 任务目标

Task 1 的原始要求包括：

1. 学习李博杰的《深入理解 AI Agent》。
2. 安装 Ollama 和本地模型。
3. 尽量手写并理解 ReAct 计算器 Agent 的代码和参数。
4. 完成文件读取 Agent。
5. 记录测试结果。

本阶段重点不只是让程序运行，还要理解 Agent 如何接收问题、选择工具、执行工具、观察结果并结束任务。

## 2. Agent 与 ReAct 理论

### 2.1 Agent 的组成

本项目可以用以下简化模型理解：

```text
Agent = LLM + 上下文 + 工具 + 程序控制
```

- **LLM**：理解用户问题、决定是否调用工具、组织回答。
- **上下文**：保存当前任务的规则、用户问题、模型回复和工具结果。
- **工具**：执行适合由程序完成的操作，例如计算或读取文件。
- **程序控制 / Harness**：管理模型调用、Action 解析、工具执行、结果回填、循环次数和错误处理。

在计算器项目中：

| 概念 | 对应实现 |
|---|---|
| LLM | Ollama 调用的 `qwen2.5:3b` |
| 上下文 | `messages` 列表 |
| 工具 | `calculator(a, b, op)` |
| 程序控制 / Harness | `react_agent()` 主循环 |
| 模型调用客户端 | Python `ollama` 包 |
| 模型运行服务 | 本地 Ollama |

### 2.2 ReAct 循环

ReAct 是 **Reasoning + Acting**，即推理和行动交替进行：

```text
Thought -> Action -> Tool -> Observation -> 继续推理 -> Final Answer
```

例如用户问“1234 乘以 456 等于多少？”：

1. 模型判断需要乘法。
2. 模型提出 `Action: calculator|1234|456|*`。
3. Python 调用计算器工具，得到 `562704.0`。
4. 程序把结果作为 `Observation` 放回上下文。
5. 模型根据工具结果输出 `Final Answer`。

`Thought` 是模型生成的普通文本，本程序不解析或验证它。程序真正执行的是 `Action`，计算结果以 Python 工具返回值为准。

### 2.3 Prompt 与 Few-shot

- **System Prompt**：发给模型的系统规则，说明角色、任务、输出格式和行为边界。
- **角色定义**：例如“你是一个 ReAct 计算器 Agent”。
- **行为边界**：例如只支持四则运算、需要计算时先调用工具。
- **输出协议**：例如要求模型输出 `Action: calculator|数字1|数字2|运算符`。
- **Few-shot**：在 Prompt 中提供输入和期望输出示例，让模型模仿任务模式或格式。

Prompt 是对模型的引导，不是代码级强制约束。程序仍需解析、验证输入，并由工具执行确定性操作。

### 2.4 上下文与消息角色

`messages` 是 Python 列表，其中每一项是一个字典：

```python
messages = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user", "content": user_query},
]
```

- `role` 表示消息角色。
- `content` 是消息正文。
- `system` 通常放系统规则。
- `user` 放用户问题；本项目也用它承载程序回传的 Observation。
- `assistant` 表示模型回复。

每轮交互后，模型回复和工具结果会追加到 `messages`。下一轮调用模型时，整个列表再次发送，因此模型能够看到当前任务此前发生的事情。

`messages` 只是本项目里的变量名，不是 Python 关键字，也不是每个 Agent 都必须使用的变量名；不同接口可能采用不同的上下文结构。

### 2.5 API、SDK 和 Ollama 的关系

```text
Python 程序
  -> ollama Python 包（SDK / 客户端）
  -> 本机 Ollama 服务
  -> qwen2.5:3b 模型
```

- **API**：程序之间约定的调用接口。
- **SDK**：便于在某种编程语言中调用 API 的代码库。
- **Python `ollama` 包**：客户端 SDK，不是模型本身。
- **Ollama**：在本机管理并运行模型的软件和服务。
- **`qwen2.5:3b`**：实际生成回复的大语言模型。

本项目的模型调用通常不需要通过互联网访问云端服务。

### 2.6 可靠性、错误处理和循环上限

- Python 计算器执行实际运算，避免依赖模型心算。
- 正则表达式解析模型输出；解析失败时形成格式错误反馈。
- `try/except` 捕获参数转换或工具执行异常，并把错误反馈给模型。
- `raise` 用于主动抛出异常，例如除数为零时抛出 `ZeroDivisionError`。
- `max_steps` 限制循环次数，避免模型持续调用而不结束。
- 工具调用成功不保证模型最终总结一定准确，最终自然语言回答仍可能需要验证。

## 3. 计算器 Agent

### 3.1 核心流程

```text
读取用户问题
  -> 准备 System Prompt 和 user 消息
  -> 调用 Ollama
  -> 提取模型回复 content
  -> 搜索 Action
  -> 调用 Python calculator
  -> 将结果或错误作为 Observation 加入 messages
  -> 再次调用模型
  -> 返回 Final Answer 或达到最大步数后停止
```

### 3.2 重要代码概念

- `def calculator(a: float, b: float, op: str) -> float`：定义计算工具。类型标注说明参数和返回值的预期类型，但 Python 默认不会像 C++ 一样强制静态类型。
- `SYSTEM_PROMPT`：普通多行字符串变量，保存发给模型的规则。
- `react_agent(user_query, max_steps=5)`：主函数；`user_query` 是输入问题，`max_steps` 是最大循环轮数。
- `ollama.chat(model=MODEL, messages=messages, stream=False)`：将模型名和上下文发给 Ollama，并等待完整回复。
- `stream=False`：关闭流式响应；程序收到完整文本后再解析。
- `response["message"]["content"]`：从 Ollama 响应对象中取出模型回复正文。
- `re.search(...)`：按预设文本模式搜索并提取 Action 参数。
- `match.group(1)`、`group(2)`、`group(3)`：依次取得正则捕获的两个参数和运算符。
- `float(...)`：将文本数字转换为 Python 浮点数。
- `messages.append(...)`：将模型回复和 Observation 添加到上下文。
- `return`：返回结果并结束当前函数。
- `if __name__ == "__main__"`：直接运行文件时执行交互入口。
- `input(...)`：从终端读取用户问题。

### 3.3 测试结果

环境记录：

- Python 3.13
- Ollama 0.40.16
- 模型 `qwen2.5:3b`
- Python 包 `ollama`

自动化测试命令：

```powershell
python -m unittest discover -s tests -v
```

记录结果：6 个测试通过，覆盖四则运算、除零、不支持的运算符、Action 执行、工具错误反馈、格式错误和最大步骤限制。

真实模型运行记录：

```text
用户输入：1234乘以456等于多少？
最终结果：562704.0
```

那次运行中，模型第一轮曾在 Action 旁附带错误数字 `564384`。程序仍执行了 Python 计算器，并将工具计算结果 `562704.0` 作为 Observation 回传。这验证了程序没有把模型附带的数字当作工具结果。

## 4. 文件读取 Agent

### 4.1 目标与流程

文件读取 Agent 将计算器工具替换为 `read_file(filepath)`：

```text
用户提出文件问题
  -> 模型提出 read_file Action
  -> Python 读取文件
  -> 文件内容或错误作为 Observation 回填
  -> 模型根据读取内容回答
```

Action 示例：

```text
Action: read_file|README.md
```

文件读取工具负责读取，模型负责根据读取结果回答问题。

### 4.2 安全限制

- 只允许读取项目目录内的文件。
- 文件必须存在且为普通文件。
- 使用 UTF-8 读取；遇到解码错误时反馈错误。
- 文件内容最多允许 10,000 个字符。
- 文件不存在、越权路径、编码错误或内容过长时，将错误转成 Observation。

路径限制很重要：不能只依赖 Prompt 要求模型不越权，程序本身也必须检查解析后的路径是否仍位于项目目录内。

### 4.3 测试与真实运行

自动化测试命令：

```powershell
python -m unittest discover -s tests -v
```

记录结果：5 个测试通过，覆盖正常读取、文件不存在、项目目录外路径、超长文件以及 ReAct 工具调用后的最终回答。

真实运行中，读取 `README.md` 后，模型总结称“README 没有描述项目是做什么的”，但该说法不准确。这说明工具调用和文件读取可以成功，Observation 已回填给模型，但模型对 Observation 的理解或总结仍可能出错。

当前 `file-reader-agent/RESULTS.md` 仍标注真实 Ollama 测试需要后续记录，因此应把这次实际运行结果补入项目记录。

## 5. 笔记中的代码版本比较

`AGENT学习第1次.md` 中有三个相关示例：基础计算器 Agent、带注释和异常处理的计算器 Agent、极简文件读取 Agent。

| 对比项 | 基础计算器 | 注释/健壮性版本 | 极简文件读取版本 |
|---|---|---|---|
| 工具 | `calculator` | `calculator` | `read_file` |
| 参数 | 两个数和运算符 | 两个数和运算符 | 文件路径 |
| 工具调度 | `tools` 字典映射工具名和函数 | 继续使用 `tools` 字典 | 直接调用文件读取函数 |
| Action 格式 | 通用工具名和参数 | 通用工具名和参数 | `read_file|filepath` |
| 错误处理 | 较少，可能直接异常退出 | 增加参数错误处理 | 简单处理 Action 格式错误 |
| 代码重点 | 展示最基本循环 | 解释代码、补充防护 | 展示 ReAct 循环迁移到另一种工具 |

共同点：

1. 通过 Ollama 与模型交互。
2. 使用 Prompt 说明模型角色和输出格式。
3. 使用 `messages` 传递对话上下文。
4. 使用 ReAct 思路，让模型输出 Action，程序执行工具，再回传 Observation。
5. 使用循环次数上限，避免 Agent 无限运行。

当前 `projects/react-calculator/main.py` 是**计算器 Agent 的改进版**，不是笔记示例的原样复制：

- 保留计算器工具和 ReAct 主循环。
- 使用更严格的 Action 正则，只接受 `calculator` 和四则运算符。
- 增加除零、非法运算符、格式错误和最大步骤处理。
- 模型名使用 `qwen2.5:3b`。
- 入口使用 `input()`，允许在终端输入问题。
- 没有使用笔记版本中的通用 `tools` 字典调度，而是直接调用 `calculator`。

## 6. Git 与 GitHub 流程记录

### 6.1 Git 和 GitHub 的关系

- **Git**：本地版本控制工具，用来记录提交、管理分支和查看历史。
- **GitHub**：远程托管 Git 仓库的平台，也提供 Issue、Pull Request、代码审查等协作功能。
- `commit` 只把版本保存在本地。
- `push` 把本地提交上传到 GitHub。
- `pull` 将远程更新下载并合并到本地。

### 6.2 本次使用的流程

```text
feature 分支开发
  -> git add 选择提交文件
  -> git commit 保存本地版本
  -> git push 上传功能分支
  -> 创建 Pull Request
  -> 合并到 main
  -> git pull 同步本地 main
  -> 创建并推送版本标签
```

本次记录：

- 分支：`feature/task-1-react-calculator`
- 本地功能提交：`f1cede6 feat(task-1): add calculator and file reader agents`
- Pull Request：`#2`
- 合并提交：`c49dd6a`
- 版本标签：`v0.1-react-basics`
- PR 已合并到 `main`，本地 `main` 已同步，标签已推送到 GitHub。

### 6.3 常用命令

```powershell
git status
git add <文件或目录>
git diff --cached --stat
git commit -m "说明本次改动"
git push -u origin <分支名>
```

团队或需要审查时，常见流程是：

```powershell
git switch main
git pull origin main
git switch -c feature/my-feature

# 修改并测试代码
git add <相关文件>
git commit -m "feat: describe change"
git push -u origin feature/my-feature
```

然后在 GitHub 创建 Pull Request，审查后合并。合并后同步本地：

```powershell
git switch main
git pull origin main
```

发布阶段版本时，可以创建带注释标签并推送：

```powershell
git tag -a v0.1-react-basics -m "complete Task 1 React basics"
git push origin v0.1-react-basics
```

本次提交没有直接使用 `git add .`，因为工作区还有无关的未跟踪中文文件/目录。只添加 Task 1 相关文件可以避免把无关内容一并提交。

## 7. Task 1 完成情况

### 已完成

- Ollama 和 `qwen2.5:3b` 可用。
- 计算器 Agent 已实现、测试，并完成真实模型调用。
- 文件读取 Agent 已实现，包含路径范围、编码和长度限制。
- 两个项目的自动化测试均通过：计算器 6 项，文件读取 5 项。
- 代码和项目 README、RESULTS 已提交并合并到 GitHub。
- PR #2 已合并到 `main`。
- 标签 `v0.1-react-basics` 已创建并推送。
- 根目录 README 和路线图已更新。

### 仍需补充或注意

- Task 1 的学习概念勾选状态在 `ROADMAP.md` 中仍未完成勾选；若要让路线图和实际进度一致，需要之后更新。
- 文件读取 Agent 的真实运行结果尚未写入 `RESULTS.md`。
- 文件读取 Agent 的模型总结不准确是已知问题，回答需要依据 Observation 验证。
- 书籍学习进度应准确表述为“重点学习了第 1、2 章与实践相关的内容”，不要称已完整读完或掌握整章，除非确实完成了阅读和笔记。
- 本地工作区存在 Task 1 以外的未跟踪文件；它们没有进入本次提交。后续操作仍应避免不加检查地 `git add .`。

## 8. 汇报用简短总结

这一阶段我用 Python 和 Ollama 实现了两个最小 ReAct Agent：计算器 Agent 和文件读取 Agent。计算器 Agent 中，模型提出 Action，Python 执行计算，结果作为 Observation 回填，模型再输出最终答案；文件读取 Agent 使用相同循环，但将工具换成受路径范围和文件长度限制的读取函数。

我通过项目理解了 Agent 中模型、上下文、工具和程序控制的分工，也理解了 Prompt、消息角色、工具调用协议、异常反馈和循环上限。自动化测试中计算器 6 项、文件读取 5 项通过；真实计算器运行得到 `562704.0`。文件读取真实运行也完成了工具调用，但模型总结出现不准确，因此需要验证最终回答。

版本管理方面，我在功能分支上提交代码，推送到 GitHub，通过 PR #2 合并到 main，并创建了 `v0.1-react-basics` 标签。Task 1 的工程交付已完成，但学习记录和文件读取真实结果仍有可补充之处。
