# Task 4 学习汇报：高级 Agent 的四种能力

## 汇报主线

本次任务完成了四个项目，分别练习并行工具与权限控制、Plan & Solve、RAG 检索增强，以及执行后的反思与修正。它们不是四套完全不同的 Agent，而是在共同的 Agent 基础上，分别加强了工具调度、复杂任务组织、知识获取和结果检查。

本汇报分为两部分：第一部分沿着 Agent 框架和程序实际运行顺序讲代码；第二部分说明这些实现与《深入理解 AI Agent：设计原理与工程实践》（李博杰）的对应关系，并指出项目没有实现到的理论边界。

---

# 第一部分：代码讲解——按照 Agent 框架与运行顺序

## 一、四个项目共用的 Agent 框架

| Agent 部分 | 在四个项目中的体现 | 主要职责 |
|---|---|---|
| LLM | Ollama 聊天模型；项目 8 另有 Embedding 模型 | 理解需求、规划、生成摘要/回答或进行反思 |
| 上下文与状态 | `messages`、`TaskState`、`PlanSolveTaskState.global_context`、检索证据 | 让模型或执行器获得当前任务需要的信息，并记录进度 |
| 工具与执行能力 | 文件工具、CSV 读取与计算、向量检索、保存文件 | 读取或改变外部数据，完成确定性工作 |
| Harness / 工作流 | 主循环、Planner/Solver 调度、权限校验、核验、停止条件 | 约束模型、调度执行、处理错误，决定继续还是结束 |

通用运行链路是：

```text
准备任务上下文
→ 模型理解、规划或提出 Action
→ Harness 校验计划/Action
→ Python 工具或工作流执行
→ 结果写入 Observation / 任务状态
→ 根据结果进入下一步或结束
```

## 二、项目 6：并行工具调用与权限控制

源码：[project-6-parallel-tools/main.py](projects/project-6-parallel-tools/main.py)

### 1. Agent 由什么组成

| 部分 | 代码实现 | 做什么 |
|---|---|---|
| LLM | `ollama_chat()` | 选择工具、填写参数，或输出最终回答 |
| 上下文/状态 | `TaskState`、`messages`、`tool_results` | 保存当前任务对话和工具结果 |
| 工具 | `read_file()`、`count_words()`、`extract_keyword()`、`delete_file()` | 读文件、统计、提取关键词或删除文件 |
| Harness/Loop | `parse_action()`、`TOOL_REGISTRY`、`agent_loop()` | 校验输出、分配权限、调度工具、回填结果并停止 |

### 2. 初始化任务状态和可用工具

`TaskState` 为本次用户请求保存消息和结果；`TOOL_REGISTRY` 登记工具函数、权限等级和说明。每次任务新建独立状态，避免历史互相污染。

### 3. Prompt 告诉模型工具协议

`SYSTEM_PROMPT` 规定模型可以返回工具调用数组，也可以返回 `final`。无依赖工具可以同一轮提出；有数据依赖的工具必须等前一轮 Observation。Prompt 是模型遵循的约定，是否真的允许执行仍由 Harness 决定。

### 4. 模型决策并由 `parse_action()` 校验

`agent_loop()` 将系统提示和当前 `messages` 发给模型。`parse_action()` 检查返回内容是否为合法 JSON、工具是否已注册、参数格式是否正确、工具数量是否在上限内。格式不对时，程序把错误反馈到上下文，让模型修正。

### 5. Harness 进行路径和权限检查

`checked_path()` 将文件路径解析后限制在 workspace 内。权限表将工具区分为 `safe` 和 `danger`：安全工具可直接执行；`delete_file` 必须经 `execute_dangerous()` 请求人工确认。确认不替代路径校验。

### 6. 执行工具：并行或等待确认

安全工具批次由 `execute_safe_batch()` 调用 `asyncio.gather()` 并行等待；每个工具的错误单独记录。危险工具不放入并发批次，逐个等待用户 `yes/no`。

```text
safe 工具 → asyncio.gather 并行执行
danger 工具 → 人工确认 → 同意才执行
```

### 7. Observation 回填并继续 Loop

工具结果追加到 `TaskState.messages`，下一轮模型便能看到真实执行结果并决定继续还是结束。`MAX_ROUNDS` 限制循环，避免无止境调用。

```text
模型 Action → JSON 校验 → 权限/路径检查 → 并行或确认执行
→ Observation 回填 → 下一轮模型 / final
```

## 三、项目 7：Plan & Solve 文档流水线

源码：[project-7-plan-solve/main.py](projects/project-7-plan-solve/main.py)

### 1. Agent 由什么组成

| 部分 | 代码实现 | 做什么 |
|---|---|---|
| Planner 模型 | `planner_agent()`、`ollama_planner()` | 尝试把用户任务拆成有序子任务 |
| 任务状态 | `SubTask`、`PlanSolveTaskState` | 记录计划、每步状态、结果、错误和中间数据 |
| 工具 | `list_md_files()`、`read_md()`、`generate_summary()`、`save_summary()`、`count_text_total()` | 完成文件流水线各步骤 |
| Harness/Scheduler | `plan_and_solve()`、`execute_document_pipeline_subtask()` | 校验/规范计划，依赖排序，按步骤循环处理文件 |

### 2. Planner 先给出整体计划

`planner_agent()` 把用户要求发送给 Planner，并要求它以结构化 JSON 返回子任务。`ollama_planner()` 使用 JSON Schema 约束返回结构。程序还检查任务 ID、描述和计划长度；如果输出不合规，尝试重试。

若模型生成的结构与标准文档流水线不匹配，Harness 会规范成内置依赖计划：

```text
list_files → read_files → generate_summaries → save_summaries → count_total_chars
```

### 3. 状态对象保存计划与数据

`PlanSolveTaskState` 保存整次任务和 `global_context`；每个 `SubTask` 记录 `pending / running / success / failed / skipped` 等状态，以及结果、错误和尝试次数。每一步的真实输出都成为后续步骤的输入。

### 4. Solver/Harness 按当前子任务执行

对于标准 Markdown 流水线，当前稳定实现由 `execute_document_pipeline_subtask()` 按子任务 ID 调用确定的工具：

1. `list_files`：列出 Markdown 文件并保存文件名列表；
2. `read_files`：根据列表逐个读取文件，保存为“文件名 → 原文”；
3. `generate_summaries`：逐篇调用模型生成摘要；
4. `save_summaries`：逐篇写入输出目录；
5. `count_total_chars`：对读取到的原文统计非空白字符数。

这解决了“一个子任务需要处理多个文件，却被误当成只调用一次工具”的问题。文件名、正文和摘要通过 `global_context` 交接，后一步不需要让模型重新猜测。

### 5. 失败处理与实际实现边界

当前步骤失败时标记 `failed`，后续依赖步骤标记 `skipped`；`retry_failed_subtask()` 可单独重试失败项。标准流水线中的工具选择和循环由 Harness 控制，模型负责规划尝试和摘要生成。因此它体现的是 Planner–Solver 的分工思想和 Plan & Solve 工作流，并非两个互相通信、各有独立上下文的完整自治 Agent。

```text
Planner 生成/规范计划
→ Scheduler 依赖排序
→ 每个子任务执行并写回 global_context
→ 失败则停止下游步骤
→ 所有步骤完成后汇总状态
```

## 四、项目 8：本地知识库 RAG

源码：[project-8-rag/main.py](projects/project-8-rag/main.py)

### 1. Agent 由什么组成

| 部分 | 代码实现 | 做什么 |
|---|---|---|
| Embedding 模型 | `OllamaClient.embedding()` | 把文本与问题转换成向量 |
| 聊天模型 | `OllamaClient.chat()` | 根据检索证据回答问题 |
| 知识上下文 | `Chunk`、`SimpleVectorStore` | 保存文本块、来源和对应向量 |
| RAG 流程 | `RAGAgent.index_directory()`、`RAGAgent.ask()` | 建索引、检索 Top-K、组装证据并生成答案 |

### 2. 启动时建立索引

`index_directory()` 扫描知识库里的 Markdown/TXT 文件；`clean_text()` 清洗空白；`split_text()` 按窗口切块并保留重叠。每个文本块由 Embedding 模型转成向量，再连同来源路径和块编号放入内存中的 `SimpleVectorStore`。

### 3. 用户问题进入查询流程

`RAGAgent.ask()` 先拒绝空问题，再把问题转成向量。`SimpleVectorStore.search()` 计算问题向量和各文档向量的余弦相似度，按相似度选出 Top-K 片段。

### 4. 把检索证据交给聊天模型

程序将问题、命中文本块和来源信息组成上下文，再调用聊天模型。Prompt 要求答案只能依据证据；没有证据就明确说明。终端展示来源文件、块编号和相似度，方便核对答案根据。

```text
索引：文件 → 清洗 → 分块 → Embedding → 向量库
查询：问题 → Embedding → 余弦相似度 → Top-K 证据
生成：问题 + 证据 → 聊天模型 → 回答与来源
```

这里的检索是固定流程，不是模型自主决定是否检索。向量库只在内存中；退出后重新索引。

## 五、项目 9：Self-Reflection CSV 分析

源码：[project-9-self-reflection/main.py](projects/project-9-self-reflection/main.py)

### 1. Agent 由什么组成

| 部分 | 代码实现 | 做什么 |
|---|---|---|
| 执行规划模型 | `execution_agent()` | 把自然语言转成 CSV 路径和统计指标 |
| 确定性执行器 | `load_csv()`、`analyze_csv()` | 读取 CSV 并用 Python 计算数值 |
| 核验器 | `verify_metrics()` | 重新核对数值与需求覆盖 |
| 反思模型 | `reflection_agent()` | 判断遗漏、清晰度问题并提出补充项 |
| 任务状态/Loop | `TaskState`、`self_reflection_main()` | 保存每轮结果，补算或在上限处停止 |

表中的“执行规划”和“反思”是不同职责；当前实现把同一个模型调用接口分别用于这两个角色，并不是两个独立部署、互相通信的模型实例。

### 2. 模型先解析需求，不负责心算

`execution_agent()` 请求模型提取文件名、列名和操作（如 `sum`、`avg`、`count_rows`）。`safe_csv_path()` 限制文件只能在 workspace 内；`load_csv()` 读取数据。列名不存在或数值不合法时，Python 报出明确错误。

### 3. Python 执行并独立核验

`analyze_csv()` 用 Python 计算总和、平均值、最值或行数。`verify_metrics()` 从原始 CSV 行重新计算，检查结果数值、行数和请求指标是否齐全。能用程序确定的事实，不交给模型自我判断。

### 4. Reflection 检查任务是否漏项

`reflection_agent()` 查看原始需求、执行结果和 Python 核验意见，返回反思内容、是否要修正以及缺少的指标。若需要补算，主循环把缺少的指标放入下一轮请求；通过后结束，达到 `MAX_REFLECT_ROUNDS` 也会停止。

```text
需求解析 → Python 读取与计算 → Python 核验
→ Reflection 检查覆盖情况
→ 补算并再检查 / 通过后结束 / 到上限后停止
```

这个项目只在当前任务内反思，不会把经验自动写入长期记忆、提示词、程序或模型参数。

## 六、四个项目放在同一条主线下

```text
项目 6：模型提出 Action → Harness 并行/确认 → Observation 回填
项目 7：Planner 拆解 → Scheduler 顺序执行 → 状态交接
项目 8：索引文档 → 检索证据 → 模型依据证据回答
项目 9：执行计算 → 确定性核验 → Reflection 补漏或结束
```

贯穿四个项目的分工是：**模型负责理解、规划或生成；Harness 负责校验、调度、权限、状态和停止；Python 负责确定性工具执行和事实核验。**

---

# 第二部分：对应书本理论知识

以下章节按“直接对应”和“辅助理解”区分。项目是教学规模的实现，只覆盖书中理论的一部分；不能因为章节相关，就说项目完整实现了整章内容。

## 1. 四个项目的共同理论基础

### 第 1 章：AI Agent 入门

- **1.1 现代 Agent = LLM + 上下文 + 工具**：四个项目都由模型、任务上下文和 Python 工具/执行能力构成。
- **1.1.1 观察空间与动作空间**：上下文决定模型能看到什么；工具及其参数决定模型可以提出什么行动。
- **1.1.5 ReAct 循环**：项目 6 明确运行“模型提出 Action—工具执行—Observation 返回—模型继续”的循环；项目 7 的通用 Solver 也使用工具调用循环。
- **1.2.2 Harness 五个功能的核心原则、1.2.3 构建有效 Agent 的核心原则**：JSON 校验、工具白名单、路径校验、状态推进、错误处理和终止条件都是围绕模型搭建的 Harness。
- **1.2.5 编排模式：工作流与自主**：项目 7 是最直接的工作流例子；项目 6 也有权限分流和执行顺序控制。
- **1.2.6 护栏与安全性**：项目 6 的危险工具人工确认和 workspace 路径检查是执行侧护栏；项目 7、8、9 的格式、证据、路径和轮数检查也体现了 Harness 约束。

### 第 2 章：上下文工程

- **2.2.3 带工具调用的多轮交互、2.2.4 用代码实现 Agent 的核心循环**：最贴合项目 6 的 Action/Observation 循环，也帮助理解项目 7 的模型交互与状态推进。
- **2.2.5 从 API 视角看上下文的构成**：项目 6 的 `messages`、项目 7 的计划与 `global_context`、项目 8 检索后加入的证据，都是模型决策所依据的上下文。
- **2.4.2 结构化提示、2.4.3 流程驱动 vs 规则堆砌、2.4.6 工具定义的设计**：项目中的 JSON 约定、工具说明和流程顺序提示，体现了这些设计问题。

## 2. 按项目对应书本章节

### 项目 6：并行工具与权限

**核心对应：**

- 第 4 章 **4.1 工具的分类**：理解读取、计算和删除等不同工具的能力与风险。
- 第 4 章 **4.2.4 工具描述的艺术、4.2.5 参数传递的保真性**：模型需要知道工具何时适用、参数如何传递。
- 第 4 章 **4.5 执行工具**：模型提议调用与 Python 真正执行是两个不同阶段。
- 第 4 章 **4.7.1 为什么需要异步**：理解异步等待 I/O、并发执行的动机。
- 第 1 章 **1.2.6 护栏与安全性**：权限分类、删除前确认、路径白名单。

**边界说明：**项目用 `asyncio.gather()` 并发执行一批独立工具，但这不等于完整的事件驱动 Agent。书中第 4.7 节还涉及事件触发、用户沟通、隔离执行环境、中断等机制，本项目没有实现这些内容。

### 项目 7：Plan & Solve

**核心对应：**

- 第 1 章 **1.2.5 编排模式：工作流与自主**：先计划、后按顺序执行，是显式工作流编排。
- 第 10 章 **10.4.4 管理者模式：中心化协调**：书中讨论 Manager 拆解任务、调度执行者、跟踪进度和处理异常；Planner/Solver 的角色分工与此有概念上的联系。
- 第 2 章 **2.4.2 结构化提示**：Planner 输出结构化计划，Harness 解析并校验。
- 第 6 章 **6.3.4 可验证性与客观性保障、6.8 Agent 的可观测性**：子任务状态、错误和执行结果让流程可检查；测试用例用于验证程序行为。

**边界说明：**书中第 10 章讲的是多 Agent 协作的管理者模式，包含 Manager 调用专门子 Agent 的协作架构。本项目并未建立多个独立进程/上下文的子 Agent 系统。当前标准文档任务由 Harness 按标准计划调度工具，模型负责规划尝试和摘要生成；因此应称为“Plan & Solve 工作流/角色分工”，不能汇报成完整的多 Agent 管理者系统。

### 项目 8：RAG

**核心对应：**

- 第 3 章 **3.2 RAG 基础：构建 Agent 的知识获取管道**：先从知识库检索，再把证据交给生成模型。
- 第 3 章 **3.2.1 文档分块（Chunking）**：长文档切块以及重叠窗口的作用。
- 第 3 章 **3.2.2 稠密嵌入：从词汇关联到语义理解**：Embedding 把问题和文本映射到向量空间。
- 第 3 章 **3.3.4 智能体化 RAG**：适合用来比较本项目与更自主的检索 Agent。

**边界说明：**本项目直接实现的是固定流程的常规 RAG：每次提问都做向量检索，然后生成答案。第 3.3.4 节的 Agentic RAG 是相关的进阶对照，不代表本项目已经实现 Agent 自主决定检索策略。项目也没有实现书中更完整的混合检索、重排或持久化知识治理。

### 项目 9：Self-Reflection

**核心对应：**

- 第 6 章 **6.2.2 工具调用型评估环境、6.3.4 可验证性与客观性保障、6.4 评估指标体系**：CSV 数据和 Python 计算构成可检查的环境事实；指标是否覆盖可以明确验证。
- 第 6 章 **6.5.1 LLM-as-a-Judge**：反思模型评审需求覆盖、结果说明是否清晰；它是判断的一层，不应取代真实数据核验。
- 第 6 章 **6.8 Agent 的可观测性、6.9 从 Benchmark 报告到系统改进**：记录每轮结果、核验问题和反思意见，有助于定位失败和迭代。
- 第 8 章 **8.1 从运行轨迹中获得学习信号**：强调评价应尽量依赖环境结果与轨迹证据，模型反思不能凭空当作事实。

**边界说明：**第 8 章讲的是从多次运行经验中评价、归纳、验证，再更新知识、指令、程序或参数的持续进化闭环。本项目只做当前 CSV 任务内的反思和补算，没有跨任务经验沉淀，也没有更新 Prompt、程序或模型。因此它与第 8 章的“从轨迹中学习”有关联，但没有实现完整持续进化。

## 3. 汇报时可以这样总结理论与实现

本次四个项目把书中的 Agent 基础框架落实到四类 Harness 能力上：项目 6 说明工具调用需要并发调度和风险护栏；项目 7 说明复杂任务可以先形成计划，再由程序跟踪子任务执行；项目 8 说明 RAG 通过分块、Embedding 和检索把外部证据加入上下文；项目 9 说明执行后要用可验证数据核验结果，并让反思模型检查需求是否遗漏。

贯穿四个项目的原则是：**模型负责理解、规划或生成；Harness 负责上下文、工具调度、权限、状态和终止；Python 尽量负责确定性执行与事实校验。**模型输出不能直接等同于执行成功，最终要看工具结果和程序状态。

## 参考代码

- [项目 6：并行工具与权限控制](projects/project-6-parallel-tools/main.py)
- [项目 7：Plan & Solve](projects/project-7-plan-solve/main.py)
- [项目 8：RAG](projects/project-8-rag/main.py)
- [项目 9：Self-Reflection](projects/project-9-self-reflection/main.py)

理论章节依据：《深入理解 AI Agent：设计原理与工程实践》，李博杰著，v1.4。章节编号以书中目录为准。
