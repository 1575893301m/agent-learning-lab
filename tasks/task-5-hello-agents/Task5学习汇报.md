# 任务 5 学习汇报：从手写 Agent 到 Agent 框架

## 一、任务概述

本周学习 Hello-Agents，完成 ReAct、Plan-and-Solve、Reflection 三个经典范式实践，并运行 LangChain 与 LangGraph 对话搜索示例。核心目标是理解手写 Agent 如何过渡到框架化开发。

## 二、Agent 基础

现代 Agent 可以概括为：

LLM + 上下文 + 工具 + 控制循环

LLM 负责理解和决策，上下文保存任务信息，工具负责访问外部环境，控制循环负责根据 Observation 继续执行。

## 三、三个经典范式

### ReAct

Thought → Action → Observation

模型边思考边行动，Python 执行工具并返回结果。

### Plan-and-Solve

先生成计划 → 按计划执行 → 汇总结果

它适合步骤较多、依赖关系明确的任务。

### Reflection

生成结果 → 反思检查 → 优化结果 → 输出最终结果

它用于发现遗漏、错误或低效方案并进行修正。

## 四、LangChain 与 LangGraph

LangChain 是 Agent 组件库，提供模型、Prompt、Message、Tool 和记忆等组件。

LangGraph 用状态图组织流程，核心概念是 State、Node、Edge 和 Checkpoint。

本次对话搜索 Agent 的流程是：

START → understand → search → answer → END

## 五、手写 Agent 与框架 Agent 的区别

手写 Agent 需要自己实现 Prompt 拼接、LLM 调用、Action 解析、工具执行、Observation 保存和循环控制。

LangChain 提供 Agent 的通用组件，LangGraph 组织状态、节点和执行流程。

手写版本通常使用 while 循环；LangGraph 使用“状态 + 节点 + 边”的图结构管理流程。

## 六、实践成果

ReAct：边思考边行动。

Plan-and-Solve：先规划再执行。

Reflection：执行后检查和优化。

LangGraph：用状态图组织对话、搜索和回答。

## 七、总结

框架没有改变 Agent 的基本原理，而是把模型调用、工具管理、状态传递和流程控制封装得更加规范。

LLM 负责理解和决策，LangChain 提供组件，LangGraph 负责编排流程，工具负责与外部环境交互。

预计汇报时间：8～9 分钟。
