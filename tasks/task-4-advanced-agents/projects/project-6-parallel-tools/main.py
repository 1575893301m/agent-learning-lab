"""Project 6: parallel tool execution with workspace permissions and confirmation."""

from __future__ import annotations

import asyncio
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
MAX_ROUNDS = int(os.getenv("AGENT_MAX_ROUNDS", "8"))
MAX_TOOL_CALLS = 12

SYSTEM_PROMPT = """你是本地文件分析 Agent。只能使用列出的工具，不能声称执行了未执行的操作。
每轮只能返回一个 JSON 对象：调用工具时格式为 {"tools":[{"name":"工具名","args":{...}}]}；
任务完成时格式为 {"final":"最终回答"}。可以在同一轮请求多个工具。
只有相互独立、无需彼此结果的调用才可放在同一轮；后续工具依赖前序结果时，等待 Observation 后再调用。
read_file 的路径必须是 workspace 内相对路径。delete_file 是危险操作，必须等待用户明确确认。
工具及参数：read_file(file_path)、count_words(text)、extract_keyword(text)、delete_file(file_path)。
"""


@dataclass
class TaskState:
    """每个用户任务独有的消息历史和工具结果。"""

    user_prompt: str
    messages: list[dict[str, str]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        # messages 是当前任务的上下文；每轮工具结果会追加到这里，供模型下一轮读取。
        if not self.messages:
            self.messages.append({"role": "user", "content": self.user_prompt})


def checked_path(file_path: str, workspace: Path = WORKSPACE) -> Path:
    """Resolve a path and reject traversal or symlink escapes from workspace."""
    root = workspace.resolve()
    candidate = (root / file_path).resolve()
    if candidate == root or not candidate.is_relative_to(root):
        raise PermissionError(f"路径必须位于工作目录内：{file_path}")
    return candidate


async def read_file(file_path: str, *, workspace: Path = WORKSPACE) -> str:
    path = checked_path(file_path, workspace)
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在：{file_path}")
    return await asyncio.to_thread(path.read_text, encoding="utf-8")


async def count_words(text: str) -> str:
    # 学习项目沿用“去空白后按字符计数”的直观定义，中英文均可用。
    return str(len(re.sub(r"\s+", "", text)))


async def extract_keyword(text: str) -> str:
    tokens = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_]{2,}", text.lower())
    counts: dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    return json.dumps([word for word, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:5]], ensure_ascii=False)


async def delete_file(file_path: str, *, workspace: Path = WORKSPACE) -> str:
    path = checked_path(file_path, workspace)
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在：{file_path}")
    await asyncio.to_thread(path.unlink)
    return f"已删除：{file_path}"


Tool = Callable[..., Awaitable[str]]
TOOL_REGISTRY: dict[str, dict[str, Any]] = {
    "read_file": {"func": read_file, "permission": "safe", "description": "读取 workspace 内文件"},
    "count_words": {"func": count_words, "permission": "safe", "description": "统计文本非空白字符数"},
    "extract_keyword": {"func": extract_keyword, "permission": "safe", "description": "提取最多五个高频关键词"},
    "delete_file": {"func": delete_file, "permission": "danger", "description": "删除 workspace 内文件，需人工确认"},
}


def parse_action(raw: str) -> dict[str, Any]:
    # 模型输出只是文本，必须先解析和校验，不能直接信任后执行工具。
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    result = json.loads(text)
    if not isinstance(result, dict):
        raise ValueError("模型响应顶层必须是 JSON 对象")
    if isinstance(result.get("final"), str):
        return result
    calls = result.get("tools")
    if not isinstance(calls, list) or not calls or len(calls) > MAX_TOOL_CALLS:
        raise ValueError(f"tools 必须是 1 到 {MAX_TOOL_CALLS} 项的数组")
    for call in calls:
        if not isinstance(call, dict) or call.get("name") not in TOOL_REGISTRY or not isinstance(call.get("args", {}), dict):
            raise ValueError("工具调用名称或参数格式无效")
    return {"tools": calls}


async def ollama_chat(messages: list[dict[str, str]]) -> str:
    payload = {"model": MODEL_NAME, "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages], "stream": False, "format": "json"}
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
    data = response.json()
    try:
        return data["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama 响应中缺少 message.content") from exc


async def execute_safe_batch(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run independent safe calls concurrently; retain per-call failures."""
    # gather 会等待这一批任务全部结束；每个任务单独捕获异常，避免一个失败拖垮整批。
    async def invoke(call: dict[str, Any]) -> dict[str, Any]:
        name, args = call["name"], call.get("args", {})
        try:
            result = await TOOL_REGISTRY[name]["func"](**args)
            return {"name": name, "args": args, "result": result, "error": None}
        except Exception as exc:  # return_exceptions=True 的显式等价处理
            return {"name": name, "args": args, "result": None, "error": f"{type(exc).__name__}: {exc}"}

    return await asyncio.gather(*(invoke(call) for call in calls))


async def execute_dangerous(
    call: dict[str, Any],
    confirm: Callable[[str], bool],
) -> dict[str, Any]:
    name, args = call["name"], call.get("args", {})
    detail = f"危险操作 {name}，参数：{json.dumps(args, ensure_ascii=False)}。确认执行？"
    if not confirm(detail):
        return {"name": name, "args": args, "result": None, "error": "用户拒绝，未执行危险操作"}
    try:
        result = await TOOL_REGISTRY[name]["func"](**args)
        return {"name": name, "args": args, "result": result, "error": None}
    except Exception as exc:
        return {"name": name, "args": args, "result": None, "error": f"{type(exc).__name__}: {exc}"}


async def agent_loop(
    state: TaskState,
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
    confirm: Callable[[str], bool] | None = None,
    max_rounds: int = MAX_ROUNDS,
) -> str:
    # 这是项目 6 的主 Loop：模型决策 → 权限判断 → 并行/确认执行 → Observation 回填。
    confirm = confirm or (lambda prompt: input(f"\n⚠ {prompt} 输入 yes 确认：").strip().lower() == "yes")
    for round_no in range(1, max_rounds + 1):
        raw = await model(state.messages)
        try:
            action = parse_action(raw)
        except (ValueError, json.JSONDecodeError) as exc:
            state.messages.extend([
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"Observation：响应格式错误（{exc}）。请按要求返回合法 JSON。"},
            ])
            continue
        if "final" in action:
            return action["final"]

        calls = action["tools"]
        # Fail closed for unknown permission metadata, and do not execute a
        # tool unless its registry declares an explicit permission level.
        safe_calls: list[dict[str, Any]] = []
        dangerous_calls: list[dict[str, Any]] = []
        invalid: list[dict[str, Any]] = []
        for call in calls:
            level = TOOL_REGISTRY[call["name"]].get("permission")
            if level == "safe":
                safe_calls.append(call)
            elif level == "danger":
                dangerous_calls.append(call)
            else:
                invalid.append({"name": call["name"], "error": "工具权限未配置，已拒绝执行"})

        # Independent safe calls run concurrently. Each dangerous call is
        # confirmed separately; a mixed batch does not silently discard reads.
        # 安全工具可以并行；危险工具不混入 gather，而是逐个确认。
        results = await execute_safe_batch(safe_calls) if safe_calls else []
        for call in dangerous_calls:
            results.append(await execute_dangerous(call, confirm))
        results.extend(invalid)
        state.tool_results.extend(results)
        state.messages.extend([
            {"role": "assistant", "content": raw},
            {"role": "user", "content": "工具执行结果（Observation）：" + json.dumps(results, ensure_ascii=False)},
        ])
        print(f"\n--- 第 {round_no} 轮 Observation ---\n" + json.dumps(results, ensure_ascii=False, indent=2))
    return f"达到最大思考轮次 {max_rounds}，停止以避免循环。"


async def main() -> None:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    sample = WORKSPACE / "doc1.txt"
    if not sample.exists():
        sample.write_text("Agent 可以并行执行互不依赖的工具，并在高危操作前进行人工确认。", encoding="utf-8")
    prompt = input("请输入文件任务（例如：读取 workspace/doc1.txt 并统计字数）：\n> ").strip()
    state = TaskState(prompt)
    result = await agent_loop(state)
    print("\n==== 最终回答 ====\n" + result)


if __name__ == "__main__":
    asyncio.run(main())
