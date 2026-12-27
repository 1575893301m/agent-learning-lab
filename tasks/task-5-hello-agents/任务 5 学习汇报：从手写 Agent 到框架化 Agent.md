# 任务 5 学习汇报：从手写 Agent 到框架化 Agent

## 一、任务概述

本周的主要任务是学习 Hello-Agents 项目，并开始接触 LangChain 和 LangGraph。

前面几个任务主要是自己用 Python 手写 Agent，理解模型调用、工具调用、记忆、重试、规划和反思等基础机制。本周进一步学习成熟框架，理解框架如何把这些功能封装成更加规范的组件和流程。

本周的学习内容包括：

1. Agent 的基础理论；
2. ReAct、Plan-and-Solve、Reflection 三种经典范式；
3. Hello-Agents 代码实践；
4. LangChain 和 LangGraph 框架；
5. 手写 Agent 与框架 Agent 的区别。

---

## 二、Agent 的基本组成

现代 Agent 可以概括为：

```text
LLM + 上下文 + 工具 + 控制循环
```

LLM 负责理解用户问题并做出决策；上下文保存系统提示词、用户问题、历史消息和工具结果；工具负责访问外部环境，例如搜索网页、读取文件和调用 API；控制循环负责让 Agent 根据工具返回的 Observation 继续执行任务。

Agent 的基本运行过程是：

```
接收用户问题
→ LLM 分析任务
→ 选择下一步行动
→ 调用工具
→ 获得 Observation
→ 根据结果继续决策
→ 输出最终答案
```

Agent 和普通程序的区别在于：普通程序通常按照固定步骤运行，而 Agent 的部分执行路径可以由模型根据当前上下文动态决定。

------

## 三、Agent 发展过程

本周学习到的 Agent 发展主线是：

```
符号主义
→ 专家系统
→ 连接主义
→ 强化学习
→ 大语言模型
→ LLM 驱动的 Agent
```

早期的符号主义系统依赖人工编写规则，例如：

```
IF 用户发烧 AND 用户咳嗽
THEN 可能存在呼吸道感染
```

专家系统由知识库和推理机构成，优点是规则清晰、过程容易解释，但它依赖人工维护，遇到没有提前写入的新情况时容易失效。

连接主义让模型从大量数据中学习模式，而不是由程序员手工写出所有规则。强化学习则进一步训练系统在不同状态下如何选择行动。

大语言模型通过海量文本预训练获得语言理解和生成能力。Agent 再通过 Prompt、上下文和工具，让大语言模型能够完成更加复杂的任务。

需要注意的是，强化学习可以用来训练 Agent 的决策策略，但本周的项目只是使用已经训练好的模型，并没有通过奖励更新模型参数。

------

## 四、三个经典 Agent 范式

### 1. ReAct

ReAct 是 Reasoning and Acting 的缩写，核心流程是：

```
Thought
→ Action
→ Observation
→ Thought
→ Action
→ Observation
```

模型先思考当前问题，然后输出 Action。Python 程序根据 Action 找到对应工具并执行，再把执行结果作为 Observation 返回给模型。

本周运行 `ReAct.py` 时，模型先判断需要搜索华为最新手机信息，然后输出：

```
Action: Search[查询华为最新手机及其主要卖点]
```

程序调用 Search 工具。如果工具执行成功，搜索结果会返回给模型；如果工具执行失败，错误信息也会作为 Observation 返回。

ReAct 的特点是：

> 边思考、边行动、边根据结果调整。

### 2. Plan-and-Solve

Plan-and-Solve 的流程是：

```
先制定完整计划
→ 按计划逐步执行
→ 汇总最终结果
```

在水果店问题中，模型先把任务拆分为：

```
记录周一数量
→ 计算周二数量
→ 计算周三数量
→ 计算三天总数
```

最后得到总数 70 个。

它和 ReAct 的区别是：

- ReAct：执行一步之后再决定下一步；
- Plan-and-Solve：先生成完整计划，再按计划执行。

### 3. Reflection

Reflection 的流程是：

```
生成初始结果
→ 反思检查
→ 优化结果
→ 再次反思
→ 输出最终结果
```

在素数函数示例中，模型最初使用试除法。反思阶段发现这种算法在数据较大时效率较低，于是建议使用埃拉托斯特尼筛法。

随后模型生成优化后的代码，并再次进行反思，确认当前算法已经比较高效。

Reflection 的作用是：

> 检查结果是否存在错误、遗漏或低效做法，并对结果进行修正。

------

## 五、LangChain

LangChain 是一个 Agent 开发组件库，主要提供：

```
模型
Prompt
Message
Tool
输出解析
Memory
```

在本周的 LangGraph 对话搜索示例中：

- `ChatOpenAI` 负责调用大语言模型；
- `HumanMessage`、`AIMessage` 和 `SystemMessage` 表示不同类型的消息；
- `TavilyClient` 提供网页搜索能力；
- `InMemorySaver` 用于保存运行期间的状态。

可以把 LangChain 理解为：

> Agent 的组件库或零件箱。

它不一定直接替你决定完整的业务流程，而是提供构建 Agent 所需要的基础组件。

------

## 六、LangGraph

LangGraph 用图结构管理 Agent 的执行流程。

它的核心概念有四个：

### 1. State（状态）

State 是节点之间传递的任务信息，里面可以保存：

```
用户问题
搜索词
搜索结果
最终答案
当前步骤
历史消息
```

### 2. Node（节点）

Node 是一个具体的处理节点，每个节点负责一项工作。

本次项目中有三个主要节点：

```
understand：理解问题
search：搜索资料
answer：生成答案
```

### 3. Edge（边）

Edge 表示节点之间的连接关系，决定下一步执行哪个节点。

本次项目的流程是：

```
START
→ understand
→ search
→ answer
→ END
```

### 4. Checkpoint（检查点）

Checkpoint 用于保存运行过程中的状态，方便继续执行、恢复任务或管理对话记忆。

------

## 七、LangGraph 对话搜索 Agent 的运行过程

用户输入：

```
Agent 是什么？
```

程序的运行过程如下：

```
用户输入问题
→ understand 节点理解问题
→ 生成搜索词“agent 什么意思”
→ search 节点调用 Tavily
→ 获取网页搜索结果
→ answer 节点调用 LLM 整理答案
→ 输出最终回答
```

在这个过程中：

- LLM 负责理解问题和生成答案；
- Tavily 负责搜索网页；
- LangGraph 负责安排节点执行顺序；
- State 负责在节点之间传递中间结果。

------

## 八、手写 Agent 与框架 Agent 的区别

### 手写 Agent

手写 Agent 需要自己实现：

```
Prompt 拼接
→ LLM 调用
→ Action 解析
→ 工具查找
→ 工具执行
→ Observation 保存
→ 循环控制
→ 错误处理
→ 结束判断
```

通常使用 `while` 循环实现。

手写 Agent 的优点是底层原理清楚、控制灵活，适合学习和定制；缺点是代码量较大，状态管理、错误处理和流程扩展比较麻烦。

### 框架 Agent

框架 Agent 把通用功能封装成组件和流程：

```
LangChain：提供模型、消息、工具等组件
LangGraph：组织状态、节点和执行流程
```

手写版本通常是：

```
while 循环
→ 判断下一步
→ 执行工具
→ 保存历史
```

LangGraph 版本则是：

```
状态 + 节点 + 边
→ 框架调度下一步
```

框架没有改变 Agent 的基本原理，只是让代码结构更加规范，也更方便处理复杂流程、分支、重试和状态保存。

------

## 九、本周实践成果

本周完成了以下实践：

1. 运行 ReAct 示例，理解 Thought、Action 和 Observation；
2. 运行 Plan-and-Solve 示例，理解先规划再执行；
3. 运行 Reflection 示例，理解执行后的检查和优化；
4. 运行 LangGraph 对话搜索 Agent；
5. 理解 LangChain 和 LangGraph 的基本分工；
6. 对比手写 Agent 和框架 Agent 的代码结构。

整体学习路线是：

```
手写 Agent
→ 经典 Agent 范式
→ LangChain 组件
→ LangGraph 流程编排
```

------

## 十、总结

本周最重要的认识是：

> Agent 的基本原理没有因为使用框架而改变，框架只是把模型调用、消息管理、工具调用、状态传递和流程控制封装成了更规范的组件。

可以用下面这句话总结：

```
LLM 负责理解和决策；
LangChain 提供 Agent 的组件；
LangGraph 负责组织状态和流程；
工具负责与外部环境交互。
```

通过本周学习，我从“自己手写 Agent”进一步过渡到了“使用框架构建 Agent”，为后续学习记忆系统、RAG、多 Agent 协作和更复杂的 Agent 应用打下了基础。