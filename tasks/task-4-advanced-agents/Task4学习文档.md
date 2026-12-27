# Task 4 学习文档：从并行工具到自我反思

本周有四个项目：项目 6 并行工具与权限控制、项目 7 Plan & Solve、项目 8 手写 RAG、项目 9 Self-Reflection。它们不是四种完全无关的 Agent，而是在前面学过的 LLM、上下文、工具、Loop 和 Harness 基础上，分别强化不同能力。

建议学习顺序：先理解项目 6 如何调度工具并保护高危动作；再看项目 7 如何先规划再执行；接着学习项目 8 的检索增强；最后看项目 9 如何在执行后检查与修正。

## 一、本周全景

| 项目 | 核心问题 | 新增机制 | 一句话记忆 |
|---|---|---|---|
| 6. 并行工具 + 权限 | 工具什么时候可以同时执行？危险操作怎么拦截？ | `asyncio.gather`、权限分类、人工确认、路径白名单 | 独立任务并行；危险动作先确认 |
| 7. Plan & Solve | 复杂任务如何拆分并跟踪进度？ | Planner、Solver、子任务状态、失败任务重试 | 先列计划，再逐项执行 |
| 8. RAG | 模型如何利用本地资料回答？ | 文本分块、Embedding、向量相似度、Top-K 检索 | 先找证据，再让模型回答 |
| 9. Self-Reflection | 如何检查结果有没有错或漏？ | 执行与反思分离、确定性校验、补算、最大轮数 | 做完检查；发现缺漏再修正 |

四个项目共享的底层结构仍然是：**Python 组织上下文并调用模型；模型决定下一步；Python 执行工具、检查结果并控制程序继续还是结束。**变化在于 Harness 增加了并行调度、计划状态、检索或反思环节。

---

## 二、项目 6：并行工具调用 + 简单权限控制

源码：[project-6-parallel-tools/main.py](projects/project-6-parallel-tools/main.py)

### 1. 学习目标

这个项目练习三件事：

1. **区分并行和串行**：互不依赖的工具可以同一轮并发；后续工具如果需要前序结果，就等 Observation 回来后再调用。
2. **限制工具权限**：安全读取与计算工具可直接执行；删除工具标记为危险，每次都要人工确认。
3. **隔离状态并限制文件范围**：一次用户任务有自己的 `TaskState`；工具只能读取或删除 workspace 中的文件。

### 2. 一轮运行的流程

```text
用户提出文件任务
   ↓
agent_loop 把用户请求和历史交给 Ollama
   ↓
模型返回 JSON：一个工具，或一组工具，或最终回答
   ↓
parse_action 校验 JSON、工具名和参数形状
   ↓
按注册表权限拆分工具
   ├─ safe 工具 → asyncio.gather 并发执行
   └─ danger 工具 → 逐项询问用户；只有 yes 才执行
   ↓
结果作为 Observation 加进 TaskState.messages
   ↓
进入下一轮；模型看到 Observation 后继续，或返回 final
```

### 3. 关键代码各自负责什么

- `TaskState`：保存当前请求的 `messages` 和工具结果。每个新请求创建自己的状态对象，不与其他任务共用对话历史。
- `TOOL_REGISTRY`：把工具名映射到 Python 函数、权限类别和说明。权限缺失时按拒绝处理。
- `checked_path()`：把相对路径解析到 workspace 内，并检查解析后的路径仍在 workspace 里，拒绝 `../` 越界路径。
- `parse_action()`：将模型文本解析成 JSON，并限制可调用工具及每轮工具数量。
- `execute_safe_batch()`：用 `asyncio.gather` 并发执行安全工具；某个调用抛错会记录成该调用的错误结果，不会吞掉整组结果。
- `execute_dangerous()`：先通过确认函数取得用户确认；拒绝时不调用删除函数。
- `agent_loop()`：负责模型调用、权限分流、执行工具、写入 Observation 和最大轮次保护。

### 4. 并行与串行的例子

**可并行：**读取 `doc1.txt` 和 `doc2.txt`。两个读取互相不需要对方的输出，可以放在同一轮。

**必须分开：**先读取一个文件，再根据读到的文本统计字数、提关键词。统计和提取都需要文本输入，所以应在读取 Observation 返回后执行。若统计和提关键词都使用同一段已读取文本，这两个计算可以再并发。

注意：程序并不自动分析任意工具的语义依赖图；它要求模型根据工具描述把独立调用组成一批，并依靠 Observation 在后续轮次继续。文档中的依赖图是可选扩展，不是当前实现。

### 5. 权限边界

- `read_file`、`count_words`、`extract_keyword` 是安全工具。
- `delete_file` 是危险工具，每次执行前单独确认。
- 即使用户确认，文件路径检查仍然生效；确认不是越权许可。
- 这是教学项目里的本地命令行确认机制，不是多用户生产环境的身份认证或授权系统。

### 6. 运行与测试

在项目目录执行：

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python main.py
```

先试：`读取 doc1.txt 并统计字数。`

再把另一个文本文件放入 `workspace/`，试：`读取 doc1.txt 和 doc2.txt，分别统计字数并提取关键词。`

危险操作可试：`删除 doc1.txt`。确认提示输入 `no` 时，文件应保留；输入 `yes` 才执行删除。

单元测试：

```powershell
python -m unittest discover -s tests -v
```

---

## 三、项目 7：Plan & Solve 分层规划 Agent

源码：[project-7-plan-solve/main.py](projects/project-7-plan-solve/main.py)

### 1. 学习目标

把“模型每次临时决定下一步”的方式，改为“先生成计划，再按计划执行”。

- **Planner** 只负责把用户的大任务拆成有序子任务，不直接操作文件。
- **Solver** 每次处理一个子任务，可以调用工具，并把完成结果写回共享的本次任务上下文。
- 调度器跟踪子任务状态；某一步失败时，不让后续依赖步骤假装成功。

### 2. 主流程

```text
原始用户需求
   ↓
planner_agent：输出 JSON 子任务数组
   ↓
PlanSolveTaskState：保存计划、每个 SubTask 和中间上下文
   ↓
按顺序逐个调用 solver_agent
   ├─ Solver 请求工具 → Python 执行 → Observation 回给 Solver
   └─ Solver finish → 子任务 success，结果写入 global_context
   ↓
失败则下游标记 skipped；需要时对 failed 子任务单独调用 retry_failed_subtask
```

### 3. 核心数据结构

`SubTask` 保存：

- `task_id`、`description`：任务标识与任务内容；
- `status`：`pending`、`running`、`success`、`failed` 或 `skipped`；
- `result`、`error`：记录成功输出或失败原因；
- `attempts`：记录执行尝试次数。

`PlanSolveTaskState` 保存整个流水线的用户请求、计划、子任务列表与 `global_context`。这个状态属于一次主任务；全局配置则单独保存在模块配置里。

### 4. Planner 与 Solver 不是同一个步骤

- Planner 的输出是“要完成哪些工作以及顺序如何”，例如列文件 → 读取内容 → 生成摘要 → 保存 → 汇总。
- Solver 的输入是“当前这一项工作”和此前结果；它通过工具逐步完成当前子任务，直到 `finish`。
- 调度器按计划顺序调用 Solver，因此这是显式工作流；不是 ReAct 那种每轮完全重新规划整项任务。

### 5. 失败与重试

`plan_and_solve()` 遇到一个失败子任务，会把它后面的任务标成 `skipped` 并停止顺序流水线，避免缺少前置数据仍继续执行。`retry_failed_subtask()` 提供单独重试入口，并限制重试次数。

一个重要细节：当前主入口不会自动重试失败项；它负责标记并停止。要重试时，调用方需对该失败任务调用 `retry_failed_subtask()`。因此“支持单独重试”不等于“默认自动重试”。

### 6. 运行与测试

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python main.py
```

输入示例：`处理 notes 下全部 Markdown：读取每篇、生成摘要并保存到 notes_summary，最后统计总字符数。`

测试命令同样是：

```powershell
python -m unittest discover -s tests -v
```

测试通过 mock Planner/Solver，验证计划解析、工具 Observation、状态更新、失败后单独重试和路径限制，不需要模型服务。

---

## 四、项目 8：手写简易向量检索 Agent（RAG）

源码：[project-8-rag/main.py](projects/project-8-rag/main.py)

### 1. 学习目标

理解“先检索相关资料，再让模型根据资料回答”的 RAG 链路，并自己实现向量存储与相似度计算，不调用向量数据库或 RAG 框架。

### 2. 两个阶段

**索引阶段：**

```text
读取 knowledge_base 下的 md/txt
   → clean_text 清洗空白
   → split_text 切成有重叠的文本块
   → Ollama embedding 接口生成每块向量
   → SimpleVectorStore 保存 Chunk 与 NumPy 向量
```

**查询阶段：**

```text
用户提问
   → 对问题生成 embedding
   → 对知识库向量计算余弦相似度
   → 取 Top-K 文本片段
   → 把片段和问题一起交给聊天模型
   → 返回基于证据的回答与来源
```

### 3. 关键代码职责

- `clean_text()`：压缩多余空格和换行。
- `split_text()`：按字符窗口切片，并用 `overlap` 保留相邻块的交叠内容，减少信息在边界处断开。
- `Chunk`：保存来源文件、块编号和原文，检索后能追溯答案来源。
- `SimpleVectorStore.add()`：将向量统一成 NumPy 数组并保存；检查空向量与维度不一致。
- `cosine_similarity()` / `search()`：手写余弦相似度，按分数降序返回 Top-K。
- `OllamaClient.embedding()`：通过 Ollama embedding API 将文本转向量；兼容新版 `/api/embed` 和旧版 `/api/embeddings`。
- `RAGAgent.ask()`：检索证据并组装回答上下文；提示模型证据不足时明确说未找到，不要编造。

### 4. Embedding 与相似度不要混为一谈

- **Embedding**：由 embedding 模型把文本变成数字向量，是向量的来源。
- **余弦相似度**：Python/NumPy 比较问题向量与文档向量方向的接近程度，是排序依据。
- **Top-K**：只取相似度最高的 K 个片段，限制交给聊天模型的上下文量。

这个项目没有“训练一个 embedding 模型”，而是调用已经存在的 Ollama embedding 模型；手写部分是向量的保存、比较和检索。

### 5. 范围与限制

- 当前向量库只在内存中，程序退出后需要重新索引；没有实现持久化数据库。
- 分块是固定字符滑窗，并非语义分块。
- 只实现稠密向量 + 余弦相似度，没有关键词混合检索或 reranker。
- 检索质量依赖 embedding 模型、分块大小、Top-K 和资料质量。

### 6. 运行与测试

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
python main.py
```

把自己的 `.md` 或 `.txt` 放入 `knowledge_base/`，再问一个能由文档回答的问题。索引会在启动时重建。

测试命令：

```powershell
python -m unittest discover -s tests -v
```

---

## 五、项目 9：基础反思（Self-Reflection）Agent

源码：[project-9-self-reflection/main.py](projects/project-9-self-reflection/main.py)

### 1. 学习目标

把任务流程从“执行并直接交付”扩展为：

```text
执行任务 → 检查结果 → 若有缺漏则修正 → 再检查 → 交付或到达上限停止
```

这里要特别注意：**模型反思不是事实校验的唯一来源。** 项目把数值计算交给 Python，并用程序再次核对统计结果；LLM 负责理解需求、检查需求覆盖和提出需要补充的指标。

### 2. 运行时三个角色

1. **执行规划**：`execution_agent()` 让模型把自然语言需求转成 CSV 路径和统计操作的 JSON 计划；模型不直接计算总和或平均值。
2. **确定性执行与核验**：`load_csv()` 读取 CSV；`analyze_csv()` 用 Python 计算；`verify_metrics()` 从原始行重新计算并比对结果、检查请求的指标有没有执行。
3. **反思与修正**：`reflection_agent()` 把原始需求、结果和确定性核验问题交给评审模型。若缺少某项，它返回 `missing`；调度器把缺项明确加到下一轮任务请求里。

### 3. 为什么需要最大反思轮数

模型可能反复认为结果有问题，也可能反思结果不稳定。`MAX_REFLECT_ROUNDS` 是终止条件：通过检查就停止；仍需修正但达到上限，也停止并说明没有继续自动修正。上限不是成功标志，达到上限不能表述为“任务已验证通过”。

### 4. 状态记录

`TaskState` 保存原始用户请求、最近一次结果、反思文字、反思轮数和每轮历史。它只属于当前 Python 进程中的一次任务，不会自动跨程序重启保存。

### 5. 运行与测试

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python main.py
```

将 CSV 放入 `workspace/`，示例请求：`读取 sales_data.csv，计算销量总和、销量平均值、单价总和，并统计行数。`

测试命令：

```powershell
python -m unittest discover -s tests -v
```

测试覆盖 Python 统计与复核、workspace 越界拦截，以及反思发现遗漏后下一轮补算；模型通过 mock，不需要启动 Ollama。

---

## 六、四个项目最容易混淆的区别

| 机制 | 它解决的问题 | 它不等于什么 |
|---|---|---|
| 并行工具调用 | 同一批无依赖工具减少等待时间 | 不是把有数据依赖的工具强行同时执行 |
| Plan & Solve | 先有明确子任务清单，并跟踪完成状态 | 不是完全动态、每一步都重做全局规划 |
| RAG | 把外部文档证据检索进当前回答上下文 | 不是训练模型，也不是永久记忆 |
| Self-Reflection | 执行后找遗漏、调用额外检查并修正 | 不是保证模型自评永远正确；确定性核验仍重要 |

## 七、推荐学习方法

每个项目按以下顺序学习，不要一开始就逐行背代码：

1. 先用一句话说出项目要解决的问题。
2. 画出上面的流程图，并指出每一步由模型还是 Python 负责。
3. 对照关键函数看代码，追踪一次完整请求的输入、Action、Observation 和最终结果。
4. 运行 README 中的示例，观察输出；再故意触发一个边界情况，例如危险操作拒绝、路径越界、空知识库或分析指标遗漏。
5. 最后回答每个项目测试/README 中的问题：当前机制的边界是什么，下一步如何扩展。

本周的总记忆句：**项目 6 让工具并发且有边界；项目 7 让任务先计划再执行；项目 8 让回答先找证据；项目 9 让结果执行后再核验和修正。**
