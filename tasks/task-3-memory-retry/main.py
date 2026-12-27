"""Task 3 项目一：带短期记忆和错误重试的本地文档 Agent。"""
# 这是一份模块说明，告诉读者本文件实现的项目是什么。

import json  # 处理模型输出和记忆数据的 JSON 格式。
import os  # 读取操作系统环境变量。
from pathlib import Path  # 用更方便的对象方式处理文件路径。
from typing import Any  # 表示某个变量可以暂时保存多种 Python 类型。

import requests  # 通过 HTTP 请求调用本地 Ollama API。

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/generate")
# 优先读取环境变量 OLLAMA_URL；没有设置时使用本机默认 API 地址。
MODEL_NAME = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")
# 模型名称也允许通过环境变量修改，默认使用 qwen2.5:3b。
MAX_RETRY = 3  # 同一轮模型输出非法 JSON 时，最多重新请求 3 次。
MAX_STEPS = 8  # 一次用户问题最多执行 8 个 ReAct 步骤。
MAX_FILE_PREVIEW = 300  # read_file 最多把文件前 300 个字符交给模型。


def list_dir(folder_path: str) -> str:
    """列出目录下的 Markdown 和纯文本文件。"""
    try:  # 文件系统操作可能失败，所以放进异常保护区。
        path = Path(folder_path).expanduser().resolve()
        if not path.exists():
            return f"【错误】路径不存在：{folder_path}"
        if not path.is_dir():
            return f"【错误】不是目录：{folder_path}"
        files = sorted(
            item.name for item in path.iterdir()
            if item.is_file() and item.suffix.lower() in {".txt", ".md"}
        )
        return f"目录 {path} 内文本文件：{files}"
    except Exception as error:
        return f"【工具异常】list_dir 执行失败：{error}"


def read_file(file_path: str) -> str:
    """读取文本文件，最多返回前 300 个字符。"""
    try:  # 读取文件可能遇到不存在、权限或编码错误。
        path = Path(file_path).expanduser().resolve()
        if not path.exists():
            return f"【错误】文件不存在：{file_path}"
        if not path.is_file():
            return f"【错误】不是文件：{file_path}"
        content = path.read_text(encoding="utf-8")
        return f"文件 {path} 片段内容：\n{content[:MAX_FILE_PREVIEW]}"
    except Exception as error:
        return f"【工具异常】read_file 执行失败：{error}"


TOOL_REGISTRY = {
    # 工具注册表：工具名称映射到真正执行的 Python 函数和说明文字。
    "list_dir": {
        "func": list_dir,
        "desc": "列出目录下的 txt/md 文件，参数：folder_path（字符串）",
    },
    "read_file": {
        "func": read_file,
        "desc": "读取文本文件前 300 个字符，参数：file_path（字符串）",
    },
}


def call_ollama(prompt: str) -> str:
    """调用 Ollama generate API，并返回模型文本。"""
    # 把模型名称、完整 Prompt 和关闭流式输出参数组成请求体。
    response = requests.post(
        OLLAMA_URL,
        json={"model": MODEL_NAME, "prompt": prompt, "stream": False},
        timeout=120,
    )
    response.raise_for_status()  # HTTP 状态码不是成功状态时抛出异常。
    payload = response.json()  # 把 Ollama 返回的 JSON 文本转换成 Python 字典。
    if not isinstance(payload.get("response"), str):
        raise ValueError("Ollama 响应缺少 response 文本")
    return payload["response"]  # 只把模型生成的正文交给后面的解析函数。


def parse_llm_output(raw_text: str) -> dict[str, Any] | None:
    """解析模型输出的 JSON；允许模型包裹 json 代码块。"""
    text = raw_text.strip()  # 删除模型输出首尾空白。
    if "```" in text:  # 兼容模型把 JSON 放进 Markdown 代码块的情况。
        parts = text.split("```")
        if len(parts) >= 3:
            text = parts[1].removeprefix("json").strip()
    try:
        parsed = json.loads(text)  # JSON 字符串 -> Python 字典或其他对象。
    except json.JSONDecodeError:
        # 小模型偶尔会在 JSON 前后添加解释文字；尝试从第一个对象开始解析。
        start = text.find("{")
        if start < 0:
            return None
        try:
            parsed, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError:
            return None
    if not isinstance(parsed, dict):  # 顶层必须是对象，不能是列表或字符串。
        return None
    if not isinstance(parsed.get("thought"), str) or not isinstance(parsed.get("action"), dict):
        return None
    action = parsed["action"]  # 取出模型决定的动作对象。
    if not isinstance(action.get("name"), str) or not isinstance(action.get("args", {}), dict):
        return None
    return parsed  # 所有结构检查通过，返回可执行的结构化结果。


def _fallback_summary(observation: str) -> str:
    """模型陷入重复读取时，从已读取片段生成一个确定性的简短摘要。"""
    # 去掉工具返回中的说明文字，只保留实际文件片段。
    content = observation.split("片段内容：", 1)[-1].strip()
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    # 按换行切分，并删除空行，得到可展示的有效内容行。
    if not lines:
        return "已读取文件，但文件片段为空。"
    selected = lines[:6]  # 只取前 6 行，避免保底摘要过长。
    return "文件摘要（基于已读取片段）：\n" + "\n".join(selected)


class DocumentAgent:
    """维护短期记忆，并通过模型规划工具调用。"""

    def __init__(self, max_steps: int = MAX_STEPS, max_retry: int = MAX_RETRY):
        self.memory: list[dict[str, Any]] = []  # 保存每轮 Thought/Action/Observation。
        self.max_steps = max_steps  # 保存本次任务允许的最大步骤数。
        self.max_retry = max_retry  # 保存每一步允许的 JSON 重试次数。

    def build_prompt(self, user_query: str) -> str:
        """将工具说明、历史轨迹和当前问题组合为模型提示词。"""
        # 把注册表中的工具说明拼成 Prompt 中的工具清单。
        tool_desc = "\n".join(
            f"{name}: {info['desc']}" for name, info in TOOL_REGISTRY.items()
        )
        # 把历史列表转换成模型能读懂的连续文本。
        history = "\n".join(
            "Thought: {thought}\nAction: {action}\nObservation: {observation}".format(
                thought=turn["thought"],
                action=json.dumps(turn["action"], ensure_ascii=False),
                observation=turn["observation"],
            )
            for turn in self.memory  # 逐条读取历史记录。
        ) or "（暂无历史记录）"  # memory 为空时给模型一个明确提示。
        return f"""你是一个 ReAct 文档 Agent。

可用工具：
{tool_desc}

输出规则：必须只输出一个 JSON 对象，不要输出额外文字或 Markdown 代码块。
格式：{{"thought":"本轮判断","action":{{"name":"工具名或finish","args":{{}}}}}}
需要结束时使用 name=finish，并在 args.result 中填写最终回答。
工具调用后会收到 Observation；必须根据 Observation 决定下一步。
read_file 返回的是文件片段；如果用户要求摘要，应直接根据该片段概括，不要因为只读取前 300 个字符就拒绝回答。

历史短期记忆：
{history}

用户当前请求：
{user_query}
"""

    def _record(self, thought: str, action: dict[str, Any], observation: str) -> None:
        # 把一轮完整轨迹追加到短期记忆中，供后续 Prompt 使用。
        self.memory.append({
            "thought": thought,
            "action": action,
            "observation": observation,
        })

    def run(self, user_query: str) -> str:
        """执行多轮 ReAct；格式错误在当前步骤内重试，工具错误会进入下一轮记忆。"""
        last_action_key: str | None = None  # 上一次 Action 的标准化字符串。
        repeated_action_count = 0  # 连续重复同一 Action 的次数。
        last_observation = ""  # 最近一次真正执行工具得到的结果。
        for step in range(self.max_steps):  # 每次循环代表一轮模型决策。
            parsed = None  # 当前轮解析失败时保持为空。
            for retry in range(self.max_retry):  # 当前轮内部专门处理 JSON 重试。
                prompt = self.build_prompt(user_query)
                if retry:
                    prompt += (
                        "\n\n上一次输出无法解析。现在必须只输出一个完整、合法的 JSON 对象，"
                        "格式为 {\"thought\":\"...\",\"action\":{\"name\":\"...\",\"args\":{}}}，不要解释。"
                    )
                raw = call_ollama(prompt)  # 请求模型生成 Thought 和 Action。
                parsed = parse_llm_output(raw)  # 尝试把模型文本解析成字典。
                if parsed is not None:
                    break
                print(f"LLM 输出格式错误，重试 {retry + 1}/{self.max_retry}")
            if parsed is None:
                return "任务失败：模型连续输出了无效 JSON。"

            thought = parsed["thought"]  # 取出模型的思考说明。
            action = parsed["action"]
            name = action["name"]
            args = action.get("args", {})
            # 排序后转 JSON，保证相同 Action 能生成相同字符串用于比较。
            action_key = json.dumps(action, ensure_ascii=False, sort_keys=True)
            print(f"\n--- Step {step + 1}/{self.max_steps} ---")
            print(f"Thought: {thought}")
            print(f"Action: {json.dumps(action, ensure_ascii=False)}")

            if name == "finish":  # finish 不是工具，而是模型宣布任务完成。
                result = args.get("result", "")
                if not isinstance(result, str) or not result.strip():
                    observation = "【错误】finish 必须提供非空的 args.result。"
                    self._record(thought, action, observation)  # 错误也要写入记忆。
                    continue
                observation = f"任务结束，结果：{result}"
                self._record(thought, action, observation)
                return result  # 返回最终答案，结束本次 run。

            if action_key == last_action_key:  # 当前 Action 与上一轮完全相同。
                repeated_action_count += 1
            else:
                repeated_action_count = 0
            last_action_key = action_key

            if repeated_action_count >= 1:
                # 相同 Action 已经有过 Observation，避免模型反复执行同一个工具。
                observation = "【提示】这个 Action 已经执行过，请直接利用已有 Observation 继续任务，不要重复调用。"
                if repeated_action_count >= 2:
                    # 模型仍然重复时触发保底，防止整个任务被无意义循环耗尽。
                    if name == "list_dir":
                        return last_observation
                    if name == "read_file":
                        return _fallback_summary(last_observation)
            else:
                tool = TOOL_REGISTRY.get(name)
                if tool is None:
                    observation = f"【错误】不存在这个工具：{name}"
                else:
                    try:
                        observation = tool["func"](**args)
                    except TypeError as error:
                        observation = f"【工具异常】参数错误：{error}"
                    except Exception as error:
                        observation = f"【工具异常】执行失败：{error}"
            if repeated_action_count == 0:
                last_observation = observation
            self._record(thought, action, observation)  # 无论成功或失败都保存 Observation。
            print(f"Observation: {observation}")  # 同时把结果显示给正在操作的用户。

        return "任务失败：达到最大步骤数，未得到最终答案。"


if __name__ == "__main__":
    agent = DocumentAgent()
    first_query = input("请输入第一个文档问题：")
    print("\n==== 第一个问题 ====")
    print(agent.run(first_query))
    second_query = input("\n请输入第二个问题（测试短期记忆）：")
    print("\n==== 第二个问题 ====")
    print(agent.run(second_query))
