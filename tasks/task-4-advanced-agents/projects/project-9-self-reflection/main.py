"""Project 9: CSV analysis followed by evidence-based reflection and repair."""

from __future__ import annotations

import asyncio
import csv
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx


OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
WORKSPACE = Path(os.getenv("AGENT_WORKSPACE", "workspace")).resolve()
MAX_REFLECT_ROUNDS = int(os.getenv("AGENT_MAX_REFLECT_ROUNDS", "3"))


@dataclass
class TaskState:
    # 保存一次“执行 → 反思 → 修正”任务的状态，不是跨程序的永久记忆。
    user_prompt: str
    raw_data: list[dict[str, str]] = field(default_factory=list)
    execution_result: dict[str, Any] | None = None
    reflection: str | None = None
    reflect_round: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)


def safe_csv_path(file_path: str, workspace: Path = WORKSPACE) -> Path:
    base = workspace.resolve()
    candidate = (base / file_path).resolve()
    if candidate == base or not candidate.is_relative_to(base):
        raise PermissionError(f"CSV 路径必须位于工作目录内：{file_path}")
    if candidate.suffix.lower() != ".csv":
        raise ValueError("仅允许读取 CSV 文件")
    return candidate


async def load_csv(file_path: str, *, workspace: Path = WORKSPACE) -> list[dict[str, str]]:
    path = safe_csv_path(file_path, workspace)
    if not path.is_file():
        raise FileNotFoundError(f"CSV 文件不存在：{file_path}")

    def read_rows() -> list[dict[str, str]]:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    return await asyncio.to_thread(read_rows)


def numeric_values(rows: list[dict[str, str]], column: str) -> list[float]:
    if rows and column not in rows[0]:
        raise KeyError(f"CSV 中不存在列：{column}")
    values: list[float] = []
    invalid: list[int] = []
    for index, row in enumerate(rows, start=2):
        raw = (row.get(column) or "").strip()
        if not raw:
            continue
        try:
            values.append(float(raw))
        except ValueError:
            invalid.append(index)
    if invalid:
        raise ValueError(f"列 {column} 含非数值内容，CSV 行号：{invalid}")
    if not values:
        raise ValueError(f"列 {column} 没有可用于统计的数值")
    return values


def analyze_csv(rows: list[dict[str, str]], requested: list[dict[str, str]]) -> dict[str, Any]:
    """Compute requested metrics deterministically; the LLM never computes totals."""
    # 数值统计由 Python 完成，避免让语言模型凭概率生成算术结果。
    metrics: list[dict[str, Any]] = []
    for request in requested:
        column, operation = request.get("column"), request.get("operation")
        if operation == "count_rows":
            metrics.append({"operation": operation, "value": len(rows)})
            continue
        if not isinstance(column, str) or not column:
            raise ValueError(f"操作 {operation} 必须指定 column")
        values = numeric_values(rows, column)
        if operation == "sum":
            value: Any = round(sum(values), 6)
        elif operation == "avg":
            value = round(sum(values) / len(values), 6)
        elif operation == "min":
            value = min(values)
        elif operation == "max":
            value = max(values)
        elif operation == "count":
            value = len(values)
        else:
            raise ValueError(f"不支持的统计操作：{operation}")
        metrics.append({"operation": operation, "column": column, "value": value, "valid_numeric_count": len(values)})
    return {"row_count": len(rows), "columns": list(rows[0].keys()) if rows else [], "metrics": metrics}


async def ollama_chat(messages: list[dict[str, str]]) -> str:
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(OLLAMA_URL, json={"model": MODEL_NAME, "messages": messages, "stream": False, "format": "json"})
        response.raise_for_status()
    try:
        return response.json()["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama 响应缺少 message.content") from exc


def parse_json(raw: str) -> Any:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    return json.loads(text)


async def execution_agent(
    user_prompt: str,
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
    workspace: Path = WORKSPACE,
) -> dict[str, Any]:
    """Ask the model to identify requested operations; Python loads and calculates."""
    # 模型负责把自然语言转换为结构化分析计划，执行和计算仍由 Python 完成。
    messages = [
        {"role": "system", "content": "你是 CSV 分析规划器。根据需求提取 file_path 和 requested 操作。只返回 JSON：{\"file_path\":\"相对文件路径\",\"requested\":[{\"operation\":\"sum|avg|min|max|count|count_rows\",\"column\":\"列名；count_rows 可省略\"}]}。不计算数值。缺少信息时用 {\"error\":\"需要澄清的内容\"}。"},
        {"role": "user", "content": user_prompt},
    ]
    plan = parse_json(await model(messages))
    if not isinstance(plan, dict):
        raise ValueError("分析计划必须是 JSON 对象")
    if "error" in plan:
        raise ValueError(str(plan["error"]))
    file_path, requested = plan.get("file_path"), plan.get("requested")
    if not isinstance(file_path, str) or not isinstance(requested, list) or not requested:
        raise ValueError("计划必须包含 file_path 和非空 requested 数组")
    rows = await load_csv(file_path, workspace=workspace)
    result = analyze_csv(rows, requested)
    result["file_path"] = file_path
    result["requested"] = requested
    return result


def verify_metrics(result: dict[str, Any]) -> list[str]:
    """Deterministically check result schema and arithmetic against row data."""
    # 这是反思之外的确定性护栏：即使评审模型判断“看起来正确”，这里发现错误仍不能通过。
    issues: list[str] = []
    rows, metrics = result.get("rows"), result.get("metrics")
    if not isinstance(rows, list) or not isinstance(metrics, list):
        return ["结果缺少 rows 或 metrics，不能独立核验"]
    if result.get("row_count") != len(rows):
        issues.append("row_count 与读取到的行数不一致")
    for metric in metrics:
        operation, column = metric.get("operation"), metric.get("column")
        if operation == "count_rows":
            expected = len(rows)
        else:
            try:
                values = numeric_values(rows, column)
            except (KeyError, ValueError) as exc:
                issues.append(str(exc))
                continue
            if operation == "sum":
                expected = round(sum(values), 6)
            elif operation == "avg":
                expected = round(sum(values) / len(values), 6)
            elif operation == "min":
                expected = min(values)
            elif operation == "max":
                expected = max(values)
            elif operation == "count":
                expected = len(values)
            else:
                issues.append(f"未知 operation：{operation}")
                continue
        if metric.get("value") != expected:
            issues.append(f"{operation}({column or ''}) 的结果为 {metric.get('value')}，正确值应为 {expected}")
    requested = result.get("requested", [])
    actual = {(item.get("operation"), item.get("column")) for item in metrics}
    for item in requested:
        key = (item.get("operation"), item.get("column"))
        if key not in actual:
            issues.append(f"遗漏需求：{key[0]}({key[1] or ''})")
    return issues


async def reflection_agent(
    user_prompt: str,
    result: dict[str, Any],
    deterministic_issues: list[str],
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
) -> tuple[str, bool]:
    # 反思 Agent 是评审者，不直接修改文件或计算数据；它提出是否需要修正以及缺少的指标。
    messages = [
        {"role": "system", "content": "你是独立结果评审 Agent。检查原始需求是否覆盖、列名/单位/结果是否清晰、结果是否与 CSV 证据一致。deterministic_issues 是程序核验出的事实，必须优先采信；不能只因为结果看起来合理就判通过。只返回 JSON：{\"reflection\":\"具体理由\",\"need_fix\":true或false,\"missing\":[{\"operation\":\"sum|avg|min|max|count|count_rows\",\"column\":\"列名\"}]}。缺失需求时把需要补算的操作填入 missing。"},
        {"role": "user", "content": f"原始需求：{user_prompt}\n程序确定性核验问题：{json.dumps(deterministic_issues, ensure_ascii=False)}\n执行结果和 CSV 证据：{json.dumps(result, ensure_ascii=False)}"},
    ]
    decision = parse_json(await model(messages))
    if not isinstance(decision, dict) or not isinstance(decision.get("need_fix"), bool) or not isinstance(decision.get("reflection"), str):
        raise ValueError("反思响应必须包含字符串 reflection 和布尔 need_fix")
    missing = decision.get("missing", [])
    if not isinstance(missing, list):
        raise ValueError("missing 必须是数组")
    return decision["reflection"], bool(deterministic_issues or decision["need_fix"]), missing


async def self_reflection_main(
    user_prompt: str,
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
    workspace: Path = WORKSPACE,
    max_reflect_rounds: int = MAX_REFLECT_ROUNDS,
) -> TaskState:
    # 主循环：执行一次 → 核验/反思 → 根据 missing 生成更明确的下一轮请求。
    if max_reflect_rounds < 1:
        raise ValueError("max_reflect_rounds 必须至少为 1")
    state = TaskState(user_prompt)
    current_request = user_prompt
    extra_requested: list[dict[str, str]] = []
    for round_no in range(1, max_reflect_rounds + 1):
        print(f"\n==== 执行阶段 {round_no} ====\n")
        try:
            result = await execution_agent(current_request, model=model, workspace=workspace)
            # Preserve source rows privately for independent verification; do not
            # ask the reflecting model to recompute financial arithmetic.
            rows = await load_csv(result["file_path"], workspace=workspace)
            result["rows"] = rows
            if extra_requested:
                result["requested"] = [*result["requested"], *extra_requested]
            issues = verify_metrics(result)
        except Exception as exc:
            state.reflection = f"执行失败：{type(exc).__name__}: {exc}"
            state.history.append({"round": round_no, "error": state.reflection})
            break

        reflection, need_fix, missing = await reflection_agent(user_prompt, result, issues, model=model)
        state.execution_result = result
        state.reflection = reflection
        state.reflect_round = round_no
        state.history.append({"round": round_no, "result": result, "deterministic_issues": issues, "reflection": reflection, "need_fix": need_fix})
        print("結果：" + json.dumps(result, ensure_ascii=False, indent=2))
        print(f"確定性校驗：{issues or '通過'}\n反思：{reflection}\n需要修正：{need_fix}")
        if not need_fix:
            # 只有反思通过且确定性核验没有问题，才结束任务。
            break
        if round_no == max_reflect_rounds:
            state.reflection += f"；已达最大反思轮数 {max_reflect_rounds}，停止自动修正。"
            break
        if missing:
            # Re-run with explicit missing metrics from reflection instead of
            # repeating a vague full task. Keep the original request intact.
            file_path = result["file_path"]
            current_request = f"读取 {file_path}，计算以下完整指标并给出结构化结果：{json.dumps([*result['requested'], *(item for item in missing if isinstance(item, dict))], ensure_ascii=False)}。原始需求：{user_prompt}"
        else:
            current_request = f"请重新核对并完成原始需求，上一轮评审意见：{reflection}。原始需求：{user_prompt}"
    if state.execution_result is not None:
        state.execution_result.pop("rows", None)
    return state


async def main() -> None:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    sample = WORKSPACE / "sales_data.csv"
    if not sample.exists():
        sample.write_text("产品,销量,单价\nA产品,100,20\nB产品,200,30\nC产品,150,25\n", encoding="utf-8-sig")
    prompt = input("请输入 CSV 分析任务：\n> ").strip()
    state = await self_reflection_main(prompt)
    print("\n==== 最终结果 ====\n" + json.dumps(state.execution_result, ensure_ascii=False, indent=2))
    print("反思结论：" + str(state.reflection))


if __name__ == "__main__":
    asyncio.run(main())
