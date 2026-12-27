"""Project 7: hierarchical Plan & Solve agent for a document-processing pipeline."""

from __future__ import annotations

import asyncio
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx


OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
WORKSPACE = Path(os.getenv("AGENT_WORKSPACE", "notes")).resolve()
OUTPUT_DIR = Path(os.getenv("AGENT_OUTPUT_DIR", "notes_summary")).resolve()
MAX_PLAN_TASKS = 20
MAX_SOLVER_STEPS = 5
MAX_RETRIES = 2

TOOL_DESCRIPTIONS = """工具：list_md_files(folder_path)、read_md(file_path)、generate_summary(text)、
save_summary(file_name, summary_text)、count_text_total(text)。路径只允许工作目录内相对路径。
"""

TOOL_NAMES = ("list_md_files", "read_md", "generate_summary", "save_summary", "count_text_total")


def fallback_document_plan() -> list[SubTask]:
    """模型多次无法输出计划时使用的安全默认流水线。"""
    return [
        SubTask("list_files", "调用 list_md_files，使用 folder_path='.' 列出工作目录中的 Markdown 文件"),
        SubTask("read_files", "根据前一步的文件列表，逐个调用 read_md 读取文件内容"),
        SubTask("generate_summaries", "根据读取到的内容调用 generate_summary 生成每个文件的摘要"),
        SubTask("save_summaries", "调用 save_summary 将摘要保存到输出目录"),
        SubTask("count_total_chars", "根据已读取内容调用 count_text_total 统计总字符数"),
    ]


DOCUMENT_PIPELINE_IDS = (
    "list_files",
    "read_files",
    "generate_summaries",
    "save_summaries",
    "count_total_chars",
)


def is_document_pipeline_request(user_query: str) -> bool:
    query = user_query.lower()
    mentions_markdown = "markdown" in query or "md" in query
    mentions_pipeline_action = any(word in query for word in ("摘要", "总结", "保存", "字符", "统计"))
    return mentions_markdown and mentions_pipeline_action


@dataclass
class SubTask:
    # Planner 生成的每一项工作都变成一个 SubTask，状态由 Solver/调度器更新。
    task_id: str
    description: str
    status: str = "pending"  # pending / running / success / failed / skipped
    result: str | None = None
    error: str | None = None
    attempts: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PlanSolveTaskState:
    # 这是一次完整流水线的状态；global_context 保存前序子任务交给后续任务的数据。
    user_prompt: str
    sub_tasks: list[SubTask] = field(default_factory=list)
    plan: str | None = None
    global_context: dict[str, Any] = field(default_factory=dict)


def parse_json(raw: str) -> Any:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    return json.loads(text)


def safe_path(path: str, root: Path, *, allow_root: bool = False) -> Path:
    base = root.resolve()
    candidate = (base / path).resolve()
    if (candidate == base and not allow_root) or not candidate.is_relative_to(base):
        raise PermissionError(f"路径必须位于工作目录内：{path}")
    return candidate


async def ollama_chat(messages: list[dict[str, str]]) -> str:
    payload = {"model": MODEL_NAME, "messages": messages, "stream": False, "format": "json"}
    async with httpx.AsyncClient(timeout=300) as client:
        response = await client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
    try:
        return response.json()["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama 响应缺少 message.content") from exc


async def ollama_text(messages: list[dict[str, str]]) -> str:
    """调用普通文本生成接口，不强制 JSON；用于摘要等自然语言内容。"""
    payload = {"model": MODEL_NAME, "messages": messages, "stream": False}
    async with httpx.AsyncClient(timeout=300) as client:
        response = await client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
    try:
        return response.json()["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama 响应缺少 message.content") from exc


async def ollama_planner(messages: list[dict[str, str]]) -> str:
    """Planner 专用结构化输出：用 JSON Schema 固定 tasks 对象形状。"""
    plan_schema = {
        "type": "object",
        "properties": {
            "tasks": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_PLAN_TASKS,
                "items": {
                    "type": "object",
                    "properties": {
                        "task_id": {"type": "string"},
                        "description": {"type": "string"},
                    },
                    "required": ["task_id", "description"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["tasks"],
        "additionalProperties": False,
    }
    payload = {"model": MODEL_NAME, "messages": messages, "stream": False, "format": plan_schema}
    async with httpx.AsyncClient(timeout=300) as client:
        response = await client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
    try:
        return response.json()["message"]["content"]
    except (KeyError, TypeError) as exc:
        raise RuntimeError("Ollama Planner 响应缺少 message.content") from exc


async def list_md_files(folder_path: str = ".", *, workspace: Path = WORKSPACE) -> str:
    # 列出工作目录本身是合法操作；文件读取仍不允许把目录根作为文件路径。
    folder = safe_path(folder_path, workspace, allow_root=True)
    if not folder.is_dir():
        raise FileNotFoundError(f"目录不存在：{folder_path}")
    names = sorted(p.relative_to(workspace.resolve()).as_posix() for p in folder.rglob("*.md") if p.is_file())
    return json.dumps(names, ensure_ascii=False)


async def read_md(file_path: str, *, workspace: Path = WORKSPACE) -> str:
    path = safe_path(file_path, workspace)
    if not path.is_file() or path.suffix.lower() != ".md":
        raise FileNotFoundError(f"Markdown 文件不存在：{file_path}")
    return await asyncio.to_thread(path.read_text, encoding="utf-8")


async def generate_summary(text: str, *, model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_text) -> str:
    messages = [
        {"role": "system", "content": "请基于用户提供的 Markdown 原文写一段准确、简洁的中文摘要，不要编造内容。"},
        {"role": "user", "content": text[:12000]},
    ]
    summary = (await model(messages)).strip()
    if not summary:
        raise ValueError("模型返回了空摘要")
    return summary


async def save_summary(file_name: str, summary_text: str, *, output_dir: Path = OUTPUT_DIR) -> str:
    name = Path(file_name).name
    if name != file_name or not name or name in {".", ".."}:
        raise PermissionError("输出文件名只能是单个文件名，不能包含路径")
    out = (output_dir.resolve() / name).resolve()
    if not out.is_relative_to(output_dir.resolve()):
        raise PermissionError("输出路径越界")
    out.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(out.write_text, summary_text, encoding="utf-8")
    return f"保存成功：{out}"


async def count_text_total(text: str) -> str:
    return str(len(re.sub(r"\s+", "", text)))


def make_tools(
    workspace: Path = WORKSPACE,
    output_dir: Path = OUTPUT_DIR,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
) -> dict[str, Callable[..., Awaitable[str]]]:
    # Planner/Solver 需要结构化 JSON；摘要需要自然语言，不能共用强制 JSON 模式。
    summary_model = ollama_text if model is ollama_chat else model
    async def list_tool(folder_path: str = ".") -> str:
        # WORKSPACE 默认已经指向 notes；兼容模型偶尔重复写出的 notes/ 前缀。
        if folder_path.replace("\\", "/").strip("/") == workspace.name:
            folder_path = "."
        return await list_md_files(folder_path, workspace=workspace)

    async def read_tool(file_path: str) -> str:
        # list_md_files 返回的是相对 WORKSPACE 的路径；去掉重复的 notes/ 前缀。
        normalized = file_path.replace("\\", "/")
        prefix = f"{workspace.name}/"
        if normalized.startswith(prefix):
            file_path = normalized[len(prefix):]
        return await read_md(file_path, workspace=workspace)

    async def summarize_tool(text: str) -> str:
        return await generate_summary(text, model=summary_model)

    async def save_tool(file_name: str, summary_text: str) -> str:
        return await save_summary(file_name, summary_text, output_dir=output_dir)

    return {
        "list_md_files": list_tool,
        "read_md": read_tool,
        "generate_summary": summarize_tool,
        "save_summary": save_tool,
        "count_text_total": count_text_total,
    }


async def planner_agent(
    user_query: str,
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_planner,
) -> list[SubTask]:
    # Planner 只拆解任务，不执行工具；这正是 Plan 与 Solve 的职责分离。
    messages = [
        {"role": "system", "content": f"你是 Planner，只负责把用户任务拆成有序、可执行的子任务，不调用工具。\n{TOOL_DESCRIPTIONS}\n只能使用这些真实工具名：{', '.join(TOOL_NAMES)}。工作目录已经是 notes，访问它时 folder_path 必须使用 '.'，不要再写 notes。请只输出 JSON 对象 {{\"tasks\":[{{\"task_id\":\"唯一名称\",\"description\":\"具体子任务\"}}]}}。先列文件、再读取、再处理和保存、最后统计与汇总；依赖前序结果的子任务必须排序在后。"},
        {"role": "user", "content": user_query},
    ]
    last_error: Exception | None = None
    for attempt in range(4):
        raw = await model(messages)
        try:
            data = parse_json(raw)
            # 不同 Ollama 模型对“只输出数组”的遵循程度不同：有的直接返回数组，
            # 有的会包一层 {"tasks": [...]} 或 {"sub_tasks": [...]}。这些结构
            # 语义相同，这里在 Harness 层统一解包，再继续做严格校验。
            if isinstance(data, dict):
                for key in ("tasks", "sub_tasks", "plan", "steps"):
                    if isinstance(data.get(key), list):
                        data = data[key]
                        break
            if not isinstance(data, list) or not data or len(data) > MAX_PLAN_TASKS:
                raise ValueError(f"规划结果必须是 1 到 {MAX_PLAN_TASKS} 项的 JSON 数组")
            tasks: list[SubTask] = []
            seen: set[str] = set()
            for item in data:
                if not isinstance(item, dict):
                    raise ValueError("每个子任务必须是 JSON 对象")
                task_id, description = item.get("task_id"), item.get("description")
                if not isinstance(task_id, str) or not task_id.strip() or task_id in seen:
                    raise ValueError("task_id 必须是非空且唯一的字符串")
                if not isinstance(description, str) or not description.strip():
                    raise ValueError(f"子任务 {task_id} 缺少 description")
                seen.add(task_id)
                tasks.append(SubTask(task_id.strip(), description.strip()))
            return tasks
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            last_error = exc
            if attempt == 3:
                break
            messages.extend([
                {"role": "assistant", "content": raw},
                {"role": "user", "content": (
                    f"上一次规划无效：{exc}。请重新规划。只输出 JSON 对象，"
                    "格式必须是 {\"tasks\":[{\"task_id\":\"唯一名称\",\"description\":\"具体步骤\"}]}，"
                    "不要输出说明文字或 Markdown。"
                )},
            ])
    # 对本项目固定的文档流水线提供兜底计划：模型负责规划时优先使用模型结果，
    # 但模型连续违反 JSON 协议时，不能让整个任务因为格式问题直接中断。
    query = user_query.lower()
    if any(word in query for word in ("markdown", "md", "摘要", "字符数", "流水线")):
        print(f"Planner 输出无效，使用内置文档流水线计划（原因：{last_error}）")
        return fallback_document_plan()
    raise ValueError(f"Planner 连续输出无效计划：{last_error}") from last_error


async def execute_document_pipeline_subtask(
    sub_task: SubTask,
    global_context: dict[str, Any],
    tools: dict[str, Callable[..., Awaitable[str]]],
) -> None:
    """按已规划的标准步骤确定性调度工具，并把结构化结果交给后续子任务。

    对批量文件任务，Harness 负责循环每个文件；LLM 只负责 Planner 规划和
    generate_summary 工具内部的摘要生成，不让 Solver 猜文件名或重复调用工具。
    """
    sub_task.status = "running"
    sub_task.attempts += 1
    try:
        if sub_task.task_id == "list_files":
            raw = await tools["list_md_files"](folder_path=".")
            files = parse_json(raw)
            if not isinstance(files, list) or any(not isinstance(name, str) for name in files):
                raise ValueError("list_md_files 必须返回文件名 JSON 数组")
            global_context["list_files"] = files
            result = json.dumps(files, ensure_ascii=False)

        elif sub_task.task_id == "read_files":
            files = global_context.get("list_files")
            if not isinstance(files, list):
                raise ValueError("缺少 list_files 结果，无法读取文件")
            contents: dict[str, str] = {}
            for file_name in files:
                contents[file_name] = await tools["read_md"](file_path=file_name)
            global_context["read_files"] = contents
            result = json.dumps(contents, ensure_ascii=False)

        elif sub_task.task_id == "generate_summaries":
            contents = global_context.get("read_files")
            if not isinstance(contents, dict):
                raise ValueError("缺少 read_files 结果，无法生成摘要")
            summaries: dict[str, str] = {}
            for file_name, content in contents.items():
                summary = await tools["generate_summary"](text=content)
                if not isinstance(summary, str) or not summary.strip():
                    raise ValueError(f"文件 {file_name} 的摘要为空")
                summaries[file_name] = summary.strip()
            global_context["generate_summaries"] = summaries
            result = json.dumps(summaries, ensure_ascii=False)

        elif sub_task.task_id == "save_summaries":
            summaries = global_context.get("generate_summaries")
            if not isinstance(summaries, dict):
                raise ValueError("缺少 generate_summaries 结果，无法保存")
            saved: list[str] = []
            for source_name, summary in summaries.items():
                stem = Path(source_name).with_suffix("").as_posix().replace("/", "__")
                output_name = f"{stem}_summary.md"
                saved.append(await tools["save_summary"](file_name=output_name, summary_text=summary))
            global_context["save_summaries"] = saved
            result = json.dumps(saved, ensure_ascii=False)

        elif sub_task.task_id == "count_total_chars":
            contents = global_context.get("read_files")
            if not isinstance(contents, dict):
                raise ValueError("缺少 read_files 结果，无法统计字符数")
            combined_text = "\n".join(contents.values())
            result = await tools["count_text_total"](text=combined_text)
            if not result.isdigit():
                raise ValueError(f"字符数工具返回了无效结果：{result}")
            global_context["count_total_chars"] = int(result)

        else:
            raise ValueError(f"未知标准流水线子任务：{sub_task.task_id}")

        sub_task.status, sub_task.result, sub_task.error = "success", result, None
    except Exception as exc:
        sub_task.status, sub_task.error, sub_task.result = "failed", f"{type(exc).__name__}: {exc}", None


async def solver_agent(
    sub_task: SubTask,
    global_context: dict[str, Any],
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
    tools: dict[str, Callable[..., Awaitable[str]]] | None = None,
    max_steps: int = MAX_SOLVER_STEPS,
) -> None:
    # Solver 一次只处理一个子任务；工具结果通过 messages 的 Observation 进入下一步。
    tools = make_tools(model=model) if tools is None else tools
    if sub_task.task_id in DOCUMENT_PIPELINE_IDS:
        await execute_document_pipeline_subtask(sub_task, global_context, tools)
        return
    # 标准文档流水线中，子任务与工具一一对应。由程序约束映射，避免依赖模型
    # 自己记住“当前步骤应该调用哪个工具”。自定义任务仍可使用完整工具集。
    expected_tool_by_task = {
        "list_files": "list_md_files",
        "read_files": "read_md",
        "generate_summaries": "generate_summary",
        "save_summaries": "save_summary",
        "count_total_chars": "count_text_total",
    }
    expected_tool = expected_tool_by_task.get(sub_task.task_id)
    if expected_tool and expected_tool in tools:
        tools = {expected_tool: tools[expected_tool]}
    sub_task.status = "running"
    sub_task.attempts += 1
    messages = [
        {"role": "system", "content": f"你是 Solver，只执行当前单个子任务。可用工具：{', '.join(tools)}。\n{TOOL_DESCRIPTIONS}\n工作目录已经是 notes，list_md_files 的 folder_path 使用 '.'。每次只输出合法 JSON：调用工具 {{\"action\":\"tool_call\",\"tool_name\":\"...\",\"args\":{{}}}}；完成后 {{\"action\":\"finish\",\"result\":\"...\"}}。不要输出解释、Markdown 或其他字段。必须先实际调用当前允许的工具并得到 Observation，才能 finish；不得凭空声称工具已执行。"},
        {"role": "user", "content": f"子任务：{sub_task.description}\n已有上下文：{json.dumps(global_context, ensure_ascii=False)}"},
    ]
    format_retries = 0
    tool_called = False
    try:
        for _ in range(max_steps):
            if tool_called:
                messages.append({
                    "role": "user",
                    "content": "当前子任务的工具已经执行并获得 Observation。现在必须输出 finish 总结此结果；不要再次调用工具。",
                })
            raw = await model(messages)
            try:
                action = parse_json(raw)
                if not isinstance(action, dict):
                    raise ValueError("Solver 响应必须是 JSON 对象")
            except (json.JSONDecodeError, ValueError) as exc:
                format_retries += 1
                if format_retries > 3:
                    raise ValueError(f"模型连续输出无效 Action：{exc}") from exc
                messages.extend([
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"输出格式错误：{exc}。请严格只输出合法 JSON，action 只能是 tool_call 或 finish。"},
                ])
                continue
            if action.get("action") == "finish":
                result = action.get("result")
                if not isinstance(result, str) or not result.strip():
                    raise ValueError("finish.result 必须是非空文本")
                # 单独重试一个已经失败的子任务时，模型可能只需根据修正后的
                # 上下文完成任务；首次执行仍然必须先调用工具，防止“空口成功”。
                if not tool_called and sub_task.attempts == 1:
                    format_retries += 1
                    if format_retries > 3:
                        raise ValueError("尚未调用工具，不能直接完成子任务")
                    messages.extend([
                        {"role": "assistant", "content": raw},
                        {"role": "user", "content": "不能直接 finish：必须先调用一个真实工具并使用其 Observation，再输出 finish。"},
                    ])
                    continue
                # 标准任务优先把真实工具 Observation 作为状态结果，避免模型的
                # finish 文本伪造“已读取/已保存”等事实；自定义任务保留模型结果。
                final_result = last_observation if expected_tool and tool_called else result
                sub_task.status, sub_task.result = "success", final_result
                global_context[sub_task.task_id] = final_result
                return
            if action.get("action") != "tool_call":
                format_retries += 1
                if format_retries > 3:
                    raise ValueError("模型连续输出无效 Action：action 只能是 tool_call 或 finish")
                messages.extend([
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": "Action 格式错误。请只输出 JSON，action 必须是 tool_call 或 finish。"},
                ])
                continue
            name, args = action.get("tool_name"), action.get("args", {})
            if name not in tools or not isinstance(args, dict):
                if not tools:
                    raise ValueError(f"当前没有可用工具，无法执行：{name}")
                format_retries += 1
                if format_retries > 3:
                    raise ValueError(f"模型连续请求当前子任务不可用的工具或参数格式错误：{name}")
                messages.extend([
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": (
                        f"当前子任务只能使用这些工具：{', '.join(tools)}；"
                        f"你请求的工具/参数无效：{name}。请根据已有上下文改用允许的工具。"
                    )},
                ])
                continue
            if tool_called:
                format_retries += 1
                if format_retries > 3:
                    raise ValueError("当前子任务的工具已经执行，模型仍重复调用工具")
                messages.extend([
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": "该工具已在当前子任务中执行。请使用已有 Observation 输出 finish，不要重复调用。"},
                ])
                continue
            # Python 真正执行工具，模型只负责提出 tool_call。
            observation = await tools[name](**args)
            tool_called = True
            last_observation = observation
            format_retries = 0
            messages.extend([
                {"role": "assistant", "content": raw},
                {"role": "user", "content": f"Observation ({name})：{observation}"},
            ])
        raise RuntimeError(f"子任务达到最大 Solver 步骤数 {max_steps}")
    except Exception as exc:
        sub_task.status, sub_task.error, sub_task.result = "failed", f"{type(exc).__name__}: {exc}", None


async def retry_failed_subtask(
    state: PlanSolveTaskState,
    task_id: str,
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
    tools: dict[str, Callable[..., Awaitable[str]]] | None = None,
    max_retries: int = MAX_RETRIES,
) -> SubTask:
    task = next((item for item in state.sub_tasks if item.task_id == task_id), None)
    if task is None:
        raise KeyError(f"未找到子任务：{task_id}")
    if task.status != "failed":
        raise ValueError("只能重试 failed 状态的子任务")
    for _ in range(max_retries):
        task.status, task.error = "pending", None
        await solver_agent(task, state.global_context, model=model, tools=tools)
        if task.status == "success":
            break
    return task


async def plan_and_solve(
    user_prompt: str,
    *,
    model: Callable[[list[dict[str, str]]], Awaitable[str]] = ollama_chat,
    tools: dict[str, Callable[..., Awaitable[str]]] | None = None,
) -> PlanSolveTaskState:
    # 先完成全局计划，再按计划顺序执行；与 ReAct 每轮临时决定下一步不同。
    state = PlanSolveTaskState(user_prompt)
    print("==== Planner：生成任务计划 ====")
    planner_model = ollama_planner if model is ollama_chat else model
    state.sub_tasks = await planner_agent(user_prompt, model=planner_model)
    if is_document_pipeline_request(user_prompt):
        planned_ids = tuple(task.task_id for task in state.sub_tasks)
        if planned_ids != DOCUMENT_PIPELINE_IDS:
            print("Planner 子任务结构与文档流水线执行器不匹配，规范化为标准依赖计划")
            state.sub_tasks = fallback_document_plan()
    state.plan = "\n".join(f"{t.task_id}. {t.description}" for t in state.sub_tasks)
    print(state.plan)
    print("\n==== Solver：按依赖顺序执行 ====")
    tools = make_tools(model=model) if tools is None else tools
    for index, task in enumerate(state.sub_tasks):
        print(f"\n[{task.task_id}] {task.description}")
        await solver_agent(task, state.global_context, model=model, tools=tools)
        print(f"状态：{task.status}；结果：{task.result or task.error}")
        # Pipeline sub-tasks may depend on prior outputs; do not run downstream
        # steps with missing prerequisites.
        if task.status == "failed":
            # 后续任务可能依赖当前结果，因此不能把它们误报为成功。
            for pending in state.sub_tasks[index + 1:]:
                pending.status = "skipped"
            break
    print("\n==== 子任务状态汇总 ====")
    for task in state.sub_tasks:
        print(f"{task.task_id}: {task.status} (尝试 {task.attempts} 次)")
    return state


async def main() -> None:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    sample = WORKSPACE / "doc1.md"
    if not sample.exists():
        sample.write_text("Plan & Solve 先规划，再按照依赖顺序执行子任务。失败任务可以单独重试。", encoding="utf-8")
    prompt = input("请输入文档流水线任务：\n> ").strip()
    await plan_and_solve(prompt)


if __name__ == "__main__":
    asyncio.run(main())
