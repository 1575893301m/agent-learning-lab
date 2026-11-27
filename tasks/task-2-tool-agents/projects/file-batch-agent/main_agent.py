"""文件批处理 Agent 3.1：模型逐轮规划工具调用，Python 负责执行和安全校验。"""

import json
from pathlib import Path
import re

import ollama

MODEL = "qwen2.5:3b"
PROJECT_ROOT = Path(__file__).resolve().parent
WORK_DIR = PROJECT_ROOT / "agent_workspace"
OUTPUT_DIR = PROJECT_ROOT / "output"
MAX_STEPS = 16

SYSTEM_PROMPT = """
你是一个 Markdown 文件批处理 Agent。用户要从工作区 Markdown 文件中筛选段落、整理总结并保存为新文件。
每轮只能输出一个 JSON 对象，不得输出 Markdown 代码围栏或额外解释。
按任务需要使用工具：list_files、read_file、filter_paragraphs、write_summary。
通常先 list_files；然后对每个文件 read_file 和 filter_paragraphs；收集完整结果后生成总结，再调用 write_summary。
工具结果会以 Observation 提供。必须根据 Observation 规划下一步，不得假设工具成功。
筛选关键词、输出文件名应从用户任务中提取；不确定时关键词用 Agent，输出文件名用 agent-summary.md。
只调用下面定义的工具，并严格遵守参数：
{"action":"list_files"}
{"action":"read_file","filename":"notes.md"}
{"action":"filter_paragraphs","filename":"notes.md","keyword":"Agent"}
{"action":"write_summary","output_name":"agent-summary.md","content":"总结正文"}
只有收到 write_summary 成功的 Observation 后，才输出 {"action":"finish","answer":"已完成的简短说明"}。
""".strip()


def _safe_child(root: Path, filename: str) -> Path:
    """解析工作区直接子文件路径，拒绝路径穿越和子目录。"""
    base = Path(root).resolve()
    candidate = (base / filename).resolve()
    if candidate.parent != base:
        raise ValueError("只能访问指定目录的直接子文件。")
    return candidate


def list_files(work_dir: Path = WORK_DIR) -> list[str]:
    """列出工作区根目录中的 Markdown 文件。"""
    root = Path(work_dir).resolve()
    if not root.is_dir():
        return []
    return sorted(path.name for path in root.glob("*.md") if path.is_file())


def read_file(filename: str, work_dir: Path = WORK_DIR) -> str:
    """读取工作区中存在的 Markdown 直接子文件。"""
    path = _safe_child(work_dir, filename)
    if path.suffix.lower() != ".md" or not path.is_file():
        raise ValueError("只能读取工作区中存在的 Markdown 文件。")
    return path.read_text(encoding="utf-8")


def filter_paragraphs(filename: str, keyword: str, work_dir: Path = WORK_DIR) -> list[str]:
    """按空行分段，并返回包含关键词的段落。"""
    if not keyword.strip():
        raise ValueError("筛选关键词不能为空。")
    content = read_file(filename, work_dir)
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", content) if part.strip()]
    return [part for part in paragraphs if keyword.casefold() in part.casefold()]


def write_summary(output_name: str, content: str, output_dir: Path = OUTPUT_DIR) -> str:
    """将非空总结写入 output 目录的新 Markdown 文件，不覆盖旧文件。"""
    if not output_name.lower().endswith(".md") or Path(output_name).name != output_name:
        raise ValueError("输出名称必须是单层 Markdown 文件名。")
    if not content.strip():
        raise ValueError("总结内容不能为空。")
    root = Path(output_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = _safe_child(root, output_name)
    if target.exists():
        raise FileExistsError(f"目标文件已存在，为避免覆盖未写入：{output_name}")
    target.write_text(content.rstrip() + "\n", encoding="utf-8")
    return f"已写入 {output_name}（{target.stat().st_size} 字节）。"


def _parse_action(content: str) -> dict:
    """解析模型返回的单个 JSON 对象。"""
    candidate = content.strip()
    candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", candidate, flags=re.IGNORECASE)
    try:
        action = json.loads(candidate)
    except json.JSONDecodeError as error:
        raise ValueError("模型输出不是有效 JSON。") from error
    if not isinstance(action, dict) or not isinstance(action.get("action"), str):
        raise ValueError("Action 必须是包含字符串 action 字段的 JSON 对象。")
    return action


def _require_text(action: dict, field: str) -> str:
    value = action.get(field)
    if not isinstance(value, str):
        raise ValueError(f"参数 {field} 必须是文本。")
    return value


def execute_action(
    action: dict,
    work_dir: Path = WORK_DIR,
    output_dir: Path = OUTPUT_DIR,
) -> tuple[str, bool]:
    """校验 Action 并执行一个工具；返回 (Observation, 是否完成)。"""
    name = action["action"]
    if name == "list_files" and set(action) == {"action"}:
        files = list_files(work_dir)
        return ("工作区没有 Markdown 文件。" if not files else json.dumps(files, ensure_ascii=False), False)
    if name == "read_file" and set(action) == {"action", "filename"}:
        return read_file(_require_text(action, "filename"), work_dir), False
    if name == "filter_paragraphs" and set(action) == {"action", "filename", "keyword"}:
        matches = filter_paragraphs(
            _require_text(action, "filename"), _require_text(action, "keyword"), work_dir
        )
        return ("没有找到匹配段落。" if not matches else "\n\n".join(matches)), False
    if name == "write_summary" and set(action) == {"action", "output_name", "content"}:
        result = write_summary(
            _require_text(action, "output_name"), _require_text(action, "content"), output_dir
        )
        return result, False
    if name == "finish" and set(action) == {"action", "answer"}:
        return _require_text(action, "answer"), True
    if name not in {"list_files", "read_file", "filter_paragraphs", "write_summary", "finish"}:
        return f"工具调用失败：未知 Action {name!r}。", False
    return f"工具调用失败：{name} 的参数不符合要求。", False


def run_agent(
    task: str,
    max_steps: int = MAX_STEPS,
    work_dir: Path = WORK_DIR,
    output_dir: Path = OUTPUT_DIR,
) -> str:
    """模型提出一步 Action，Harness 执行并把 Observation 回填给模型。"""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": task},
    ]
    summary_written = False
    for step in range(max_steps):
        response = ollama.chat(model=MODEL, messages=messages, stream=False)
        content = response["message"]["content"].strip()
        print(f"\n--- Agent step {step + 1}/{max_steps} ---\n{content}")
        try:
            action = _parse_action(content)
            observation, finished = execute_action(action, work_dir, output_dir)
            if action["action"] == "write_summary" and not observation.startswith("工具调用失败："):
                summary_written = True
        except (ValueError, OSError) as error:
            observation = f"Action 解析或执行错误：{error}。请修正后只输出一个合法 JSON Action。"
            finished = False
        if finished:
            if not summary_written:
                observation = "任务尚未完成：必须先成功写入总结文件。"
                messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user", "content": f"Observation: {observation}"})
                continue
            return observation
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content": f"Observation: {observation}"})
        print(f"Observation: {observation[:500]}")
    return "超过最大步骤限制，任务未确认完成。"


if __name__ == "__main__":
    task = input("请输入文件批处理任务：")
    try:
        print("\n==== 最终结果 ====\n" + run_agent(task))
    except ollama.ResponseError as error:
        print(f"\nOllama 请求失败（HTTP {error.status_code}）：{error.error or error}")
    except (ConnectionError, TimeoutError) as error:
        print(f"\n无法连接 Ollama：{error}。请确认 Ollama 正在运行并监听本机地址。")
