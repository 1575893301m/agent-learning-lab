# 项目 9：基础反思（Self-Reflection）Agent

## 学习目标

- 模型根据用户需求识别 CSV、列和所需统计项目。
- Python 负责读取数据并确定性计算，避免让 LLM 心算数值。
- 反思 Agent 对照原始需求、结果和程序核验意见；遗漏时返回待补指标。
- 执行→反思→修正有最大轮数，防止无限循环。

## 运行

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python main.py
```

把 CSV 放在默认 `workspace/` 目录中，输入例如：

```text
读取 sales_data.csv，计算销量总和和平均值、单价总和，并统计行数。
```

可以通过 `AGENT_WORKSPACE`、`AGENT_MAX_REFLECT_ROUNDS`、`OLLAMA_URL`、`OLLAMA_MODEL` 配置。仅允许读取 workspace 内的 CSV 文件。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试覆盖确定性统计、错误列校验、反思发现需求遗漏后补算；模型调用通过 mock，不需要 Ollama。
