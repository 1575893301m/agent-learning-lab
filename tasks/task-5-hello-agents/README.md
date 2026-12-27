# Task 5：Hello-Agents 框架入门

## 来源

示例来自 [Datawhale Hello-Agents](https://github.com/datawhalechina/hello-agents)，上游提交为 `8e7cfaac1449512e12d85d8bf10271bfa39a8b9e`。代码作者归属上游项目。本目录代码快照按 CC BY-NC-SA 4.0 用于非商业学习，完整许可证见 [LICENSE](examples/LICENSE.txt)。修改版沿用相同许可证。

学习修改包括 ReAct 示例问题，以及 LangGraph 启动时跳过 Tavily Key 的强制检查。搜索成功仍需要真实 Key，搜索失败时使用原示例的后备逻辑。

## 运行

分别进入 `examples/chapter4` 或 `examples/langgraph`，安装各自依赖，复制 `.env.example` 为 `.env`，填写服务配置。

```powershell
python -m pip install -r requirements.txt
```

第 4 章分别运行 `python ReAct.py`、`python Plan_and_solve.py`、`python Reflection.py`。LangGraph 运行 `python Dialogue_System.py`。

Ollama 需准备 `qwen2.5:7b` 并启动服务。SerpApi 与 Tavily 分别需要自己的搜索密钥。不要提交真实 `.env`。

## 学习结果与边界

已运行三个经典范式示例和 LangGraph 搜索示例。Reflection 生成的代码没有自动执行测试。LangGraph 示例是固定搜索工作流，流程为 `START → understand → search → answer → END`，搜索由流程安排。

`InMemorySaver` 是 LangGraph 的进程内检查点组件，跨问题记忆还取决于 thread_id 和节点是否使用历史。视频学习及第 5、7 章的完整实践仍需继续。

上传前验证代码语法，模型和搜索服务的实际运行依赖本地配置及网络。
